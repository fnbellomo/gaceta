"""Regresión: --solo-descarga y después corrida completa sobre la misma DB.

Antes, la corrida completa veía status='parsed', armaba item_ids=[] y marcaba el
boletín 'done' sin llamar nunca al extractor. Todo con gaceta.extraction stub
(extract_live / submit_batch / collect_batch reemplazados): sin red, sin LLM.
"""

from __future__ import annotations

import asyncio
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import duckdb
import pytest

import gaceta.sources  # noqa: F401  # isort: skip
from gaceta.extraction import ExtractionOutcome, ExtractionSettings
from gaceta.parser.schemas import Item
from gaceta.pipeline import orchestrator
from gaceta.pipeline.store import Store
from gaceta.scrapers.base import ScrapedPdf

DAY = date(2026, 12, 3)


def _items() -> list[Item]:
    return [
        Item(part="P", entity="MINISTERIO A", body="Resolución 1 " * 10, final_line="", from_page=0, to_page=0),
        Item(part="P", entity="MINISTERIO B", body="Resolución 2 " * 10, final_line="", from_page=1, to_page=1),
    ]


class _Harness:
    """Fake source/scraper/section around orchestrator.run()."""

    def __init__(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, part: str = "P") -> None:
        self.db = tmp_path / "g.duckdb"
        self.data = tmp_path / "data"
        pdf_path = self.data / "nacion" / "2026" / "12" / f"{DAY.isoformat()}-primera.pdf"
        pdf_path.parent.mkdir(parents=True)
        pdf_path.write_bytes(b"%PDF-1.4 stub")
        self.pdf = ScrapedPdf("nacion", DAY, "primera", pdf_path)
        self.part = part
        self.downloads = 0
        self.parses = 0
        self.extract_calls: list[list[str]] = []
        self.fail_next = False
        self.batch_submits = 0
        self.submitted: list = []
        harness = self

        class FakeScraper:
            issues: list = []

            async def download_date(self, fecha, destdir, client):  # noqa: ANN001
                harness.downloads += 1
                return [harness.pdf]

        def _ok(inp, mode: str = "live") -> ExtractionOutcome:  # noqa: ANN001
            return ExtractionOutcome(
                inp.item_id, inp.item_type, "acto_normativo", "stub", "ok",
                output={"tipo_ok": True}, usage={}, mode=mode,
            )

        async def fake_extract_live(inputs, model, **kw):  # noqa: ANN001, ANN003
            harness.extract_calls.append([i.meta["entity"] for i in inputs])
            if harness.fail_next:
                harness.fail_next = False
                return [
                    ExtractionOutcome(
                        i.item_id, i.item_type, "acto_normativo", "stub", "error",
                        error="ModelUnavailableError: 503", transient=True,
                    )
                    for i in inputs
                ]
            return [_ok(i) for i in inputs]

        async def fake_submit(inputs, model, jobs, run_id, **kw):  # noqa: ANN001, ANN003
            harness.batch_submits += 1
            harness.submitted = inputs
            return [
                ExtractionOutcome(i.item_id, i.item_type, "acto_normativo", "stub", "pending", mode="batch")
                for i in inputs
            ]

        async def fake_collect(model, jobs, run_id, **kw):  # noqa: ANN001, ANN003
            return [_ok(i, "batch") for i in harness.submitted]

        section = SimpleNamespace(page_range=None, page_range_detector=None)
        source = SimpleNamespace(scraper=FakeScraper, sections={"primera": section})

        def fake_parse(pdf, profiles, pages):  # noqa: ANN001
            harness.parses += 1
            return [it.model_copy(update={"part": harness.part}) for it in _items()]

        monkeypatch.setattr(orchestrator, "all_sources", lambda: {"nacion": source})
        monkeypatch.setattr(orchestrator, "get_section", lambda p, s: section)
        monkeypatch.setattr(orchestrator, "_parse_boletin", fake_parse)
        monkeypatch.setattr(orchestrator, "_pdf_page_count", lambda path: 2)
        monkeypatch.setattr(orchestrator, "extract_live", fake_extract_live)
        monkeypatch.setattr(orchestrator, "submit_batch", fake_submit)
        monkeypatch.setattr(orchestrator, "collect_batch", fake_collect)

    def run(self, *, skip_extraction: bool, mode: str = "live") -> None:
        asyncio.run(
            orchestrator.run(
                provincias=["nacion"],
                desde=DAY,
                hasta=DAY,
                seccion_filter="primera",
                data_dir=self.data,
                db_path=self.db,
                concurrency=1,
                skip_download=False,
                skip_extraction=skip_extraction,
                extraction=ExtractionSettings(model="stub", mode=mode),  # type: ignore[arg-type]
            )
        )

    def status(self) -> str:
        con = duckdb.connect(str(self.db), read_only=True)
        try:
            return con.execute("SELECT status FROM boletines").fetchone()[0]
        finally:
            con.close()

    def count(self, table: str) -> int:
        con = duckdb.connect(str(self.db), read_only=True)
        try:
            return con.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
        finally:
            con.close()


def test_split_only_then_full_run_extracts_pending_items(tmp_path, monkeypatch) -> None:
    h = _Harness(tmp_path, monkeypatch)
    h.run(skip_extraction=True)  # --solo-descarga
    assert h.extract_calls == []
    assert h.status() == "parsed"

    h.run(skip_extraction=False)  # corrida completa
    assert h.extract_calls == [["MINISTERIO A", "MINISTERIO B"]]
    assert h.status() == "done"
    assert h.parses == 1  # no re-split
    assert h.count("items_raw") == 2  # no duplicated items
    assert h.count("items_extraction") == 2

    h.run(skip_extraction=False)  # second full run: nothing pending
    assert len(h.extract_calls) == 1
    assert h.parses == 1


def test_full_run_from_scratch_extracts_once(tmp_path, monkeypatch) -> None:
    h = _Harness(tmp_path, monkeypatch)
    h.run(skip_extraction=False)
    h.run(skip_extraction=False)
    assert len(h.extract_calls) == 1
    assert h.status() == "done"


def test_skipped_items_count_as_complete(tmp_path, monkeypatch) -> None:
    h = _Harness(tmp_path, monkeypatch, part="TRIMESTRALES")  # classify -> 'skip'
    h.run(skip_extraction=True)
    assert h.status() == "parsed"
    h.run(skip_extraction=False)
    assert h.status() == "done"
    assert h.extract_calls == []
    assert h.count("items_extraction") == 2
    assert h.count("extractions") == 0


def test_failed_extraction_is_retried_on_next_run(tmp_path, monkeypatch) -> None:
    h = _Harness(tmp_path, monkeypatch)
    h.run(skip_extraction=True)
    h.fail_next = True  # 503 transitorio: no se marca, se reintenta
    h.run(skip_extraction=False)
    assert h.status() == "parsed"
    assert h.count("items_extraction") == 0
    h.run(skip_extraction=False)
    assert len(h.extract_calls) == 2
    assert h.extract_calls[1] == ["MINISTERIO A", "MINISTERIO B"]
    assert h.status() == "done"
    assert h.count("extractions") == 2


def test_batch_mode_submits_once_then_collect_closes_boletin(tmp_path, monkeypatch) -> None:
    h = _Harness(tmp_path, monkeypatch)
    h.run(skip_extraction=False, mode="batch")
    assert h.batch_submits == 1 and h.extract_calls == []
    assert h.status() == "parsed"
    h.run(skip_extraction=False, mode="batch")  # rerun: nothing resubmitted
    assert h.batch_submits == 1
    assert h.status() == "parsed"

    with Store(h.db) as store:
        # collect_batches busca modelos con jobs pendientes en extraction_jobs
        store.connection.execute(
            "INSERT INTO extraction_jobs (job_id, run_id, item_id, item_type, schema_type, model, mode,"
            " output_mode, schema_version, prompt_version, status) VALUES"
            " ('j', 'r', 'x', 't', 't', 'stub', 'batch', 'native', 'v', 'v', 'pending')"
        )
        counts = asyncio.run(orchestrator.collect_batches(store))
    assert counts == {"ok": 2}
    assert h.status() == "done"
    assert h.count("extractions") == 2
    assert h.count("items_extraction") == 2


def test_existing_db_without_items_extraction_table(tmp_path) -> None:
    """DB created before the fix: Store adds the table and reads pending items."""
    db = tmp_path / "old.duckdb"
    con = duckdb.connect(str(db))
    con.execute(
        "CREATE TABLE boletines (id TEXT PRIMARY KEY, provincia TEXT NOT NULL, fecha DATE NOT NULL,"
        " seccion TEXT NOT NULL, pdf_path TEXT, status TEXT NOT NULL DEFAULT 'pending',"
        " downloaded_at TIMESTAMP, error_msg TEXT)"
    )
    con.execute(
        "CREATE TABLE items_raw (id TEXT PRIMARY KEY, boletin_id TEXT NOT NULL REFERENCES boletines(id),"
        " part TEXT, subpart TEXT, entity TEXT, body TEXT, final_line TEXT, from_page INTEGER, to_page INTEGER)"
    )
    con.execute("INSERT INTO boletines VALUES ('b1','nacion','2026-12-03','primera',NULL,'parsed',NULL,NULL)")
    con.execute("INSERT INTO items_raw VALUES ('i1','b1','P',NULL,'X','cuerpo',NULL,3,4)")
    con.close()

    with Store(db) as store:
        pending = store.pending_extraction_items("b1")
        assert [(i, it.entity, it.final_line, it.from_page) for i, it in pending] == [("i1", "X", "", 3)]
        store.mark_items_extracted([("i1", "ok", None)])
        assert store.pending_extraction_items("b1") == []


def test_incremental_split_only_does_not_restart_from_parsed(tmp_path) -> None:
    with Store(tmp_path / "g.duckdb") as store:
        b1 = store.upsert_boletin("nacion", date(2026, 12, 1), "primera", "a.pdf")
        b2 = store.upsert_boletin("nacion", date(2026, 12, 2), "primera", "b.pdf")
        store.set_boletin_status(b1, "parsed")
        store.set_boletin_status(b2, "done")
        # full run: the parsed day is still pending extraction
        assert store.get_oldest_pending_date(["nacion"]) == date(2026, 12, 1)
        # split-only run: parsed counts as complete
        assert store.get_oldest_pending_date(["nacion"], None, ("done", "parsed")) is None
        assert store.get_latest_done_date(["nacion"], None, ("done", "parsed")) == date(2026, 12, 2)
