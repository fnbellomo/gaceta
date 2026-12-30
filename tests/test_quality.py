"""Quality check and the scraper failures it is meant to keep visible.

No network. PDFs are tiny in-memory documents; HTTP is httpx.MockTransport.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
from datetime import date
from pathlib import Path

import httpx
import pytest
import pymupdf
from bs4 import BeautifulSoup

from gaceta.extraction import classify
from gaceta.parser.schemas import Item
from gaceta.pipeline.orchestrator import _extract_items
from gaceta.pipeline.quality import QualityRun, measure_items, threshold_for
from gaceta.pipeline.store import Store
from gaceta.scrapers.base import ScrapeIssue
from gaceta.scrapers.caba import CabaScraper
from gaceta.scrapers.cordoba import _infer_seccion
from gaceta.scrapers.gba import GbaScraper
from gaceta.scrapers.nacion import NacionScraper, edition_date_from_text
from gaceta.sources.gba import SECTIONS


def _item(entity: str, body: str, final_line: str = "") -> Item:
    return Item(
        part="PARTE",
        entity=entity,
        body=body,
        final_line=final_line,
        from_page=0,
        to_page=0,
    )


def _long_body() -> str:
    return "texto del aviso " * 10


def _pdf_with_text(text: str) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), text)
    data = doc.tobytes()
    doc.close()
    return data


def test_measure_items_counts_short_empty_and_long_entity() -> None:
    items = [
        _item("ACME S.A.", _long_body(), "e. 24/11/2026"),
        _item("", "corto", ""),
        _item("Z" * 240, "", "firma"),
    ]
    metrics = measure_items(items)
    assert metrics.n_items == 3
    assert metrics.n_empty_body == 1
    assert metrics.n_long_entity == 1
    assert metrics.pct_short_body == 200 / 3
    assert metrics.pct_no_entity == 100 / 3
    assert metrics.pct_final_line == 200 / 3


def test_measure_items_empty() -> None:
    metrics = measure_items([])
    assert metrics.n_items == 0
    assert metrics.pct_short_body == 0


def test_zero_items_on_configured_section_is_a_hard_failure() -> None:
    run = QualityRun(["nacion"], date(2026, 11, 24), date(2026, 11, 24))
    run.add_section(
        provincia="nacion",
        fecha=date(2026, 11, 24),
        seccion="primera",
        items=[],
        n_pages=10,
        pdf_sha256="abc",
        pdf_path="primera.pdf",
    )
    assert run.sections[0].level == "error"
    assert run.hard_failures()


def test_zero_pages_means_the_section_was_not_published() -> None:
    run = QualityRun(["caba"], date(2026, 11, 26), date(2026, 11, 26))
    run.add_section(
        provincia="caba",
        fecha=date(2026, 11, 26),
        seccion="edictos",
        items=[],
        n_pages=0,
        pdf_sha256="abc",
        pdf_path="boletin.pdf",
    )
    assert run.sections[0].level == "warning"
    assert run.hard_failures() == []


def test_optional_section_with_zero_items_is_not_a_hard_failure() -> None:
    run = QualityRun(["caba"], date(2026, 11, 24), date(2026, 11, 24))
    run.add_section(
        provincia="caba",
        fecha=date(2026, 11, 24),
        seccion="trimestrales",
        items=[],
        n_pages=0,
        pdf_sha256=None,
        pdf_path=None,
    )
    assert run.sections[0].level == "info"
    assert run.hard_failures() == []


def test_count_outside_band_warns_but_does_not_fail_strict() -> None:
    items = [_item("ACME", _long_body(), "firma") for _ in range(5)]
    run = QualityRun(["nacion"], date(2026, 11, 24), date(2026, 11, 24))
    run.add_section(
        provincia="nacion",
        fecha=date(2026, 11, 24),
        seccion="primera",
        items=items,
        n_pages=4,
        pdf_sha256="abc",
        pdf_path=None,
    )
    assert run.sections[0].level == "warning"
    assert run.sections[0].items_per_page == 1.25
    assert run.hard_failures() == []


def test_missing_final_line_is_not_a_failure() -> None:
    items = [_item(f"ENTIDAD {i}", _long_body()) for i in range(40)]
    run = QualityRun(["nacion"], date(2026, 11, 24), date(2026, 11, 24))
    run.add_section(
        provincia="nacion",
        fecha=date(2026, 11, 24),
        seccion="primera",
        items=items,
        n_pages=8,
        pdf_sha256="abc",
        pdf_path=None,
    )
    assert run.sections[0].pct_final_line == 0
    assert run.sections[0].level == "ok"
    assert run.hard_failures() == []


def test_short_bodies_and_long_entities_warn() -> None:
    items = [_item("A" * 240, "corto") for _ in range(20)]
    run = QualityRun(["nacion"], date(2026, 11, 24), date(2026, 11, 24))
    finding = run.add_section(
        provincia="nacion",
        fecha=date(2026, 11, 24),
        seccion="primera",
        items=items,
        n_pages=5,
        pdf_sha256="abc",
        pdf_path=None,
    )
    assert finding.level == "warning"
    assert any("body corto" in message for message in finding.messages)
    assert any("entidades largas" in message for message in finding.messages)
    assert run.hard_failures() == []


def test_duplicate_pdf_across_dates_fails_both_rows() -> None:
    digest = "ab" * 32
    items = [_item(f"E{i}", _long_body(), "firma") for i in range(20)]
    run = QualityRun(["nacion"], date(2026, 11, 24), date(2026, 11, 25))
    for fecha in (date(2026, 11, 24), date(2026, 11, 25)):
        run.add_section(
            provincia="nacion",
            fecha=fecha,
            seccion="primera",
            items=items,
            n_pages=6,
            pdf_sha256=digest,
            pdf_path=f"{fecha}-primera.pdf",
        )
    assert run.sections[0].duplicate_of == date(2026, 11, 25)
    assert run.sections[1].duplicate_of == date(2026, 11, 24)
    assert len(run.hard_failures()) == 2


def test_same_hash_on_different_sections_of_one_day_is_not_a_duplicate() -> None:
    """CABA stores six logical sections in one physical PDF."""
    digest = "cd" * 32
    day = date(2026, 11, 24)
    run = QualityRun(["caba"], day, day)
    run.add_section(
        provincia="caba",
        fecha=day,
        seccion="decretos",
        items=[_item(f"D{i}", _long_body()) for i in range(90)],
        n_pages=400,
        pdf_sha256=digest,
        pdf_path="boletin.pdf",
    )
    run.add_section(
        provincia="caba",
        fecha=day,
        seccion="comunicados",
        items=[_item(f"C{i}", _long_body()) for i in range(30)],
        n_pages=40,
        pdf_sha256=digest,
        pdf_path="boletin.pdf",
    )
    assert all(row.duplicate_of is None for row in run.sections)
    assert run.hard_failures() == []


def test_silent_empty_weekday_warns_and_weekend_is_info() -> None:
    run = QualityRun(["nacion"], date(2026, 11, 24), date(2026, 11, 28))
    run.note_day_without_pdfs("nacion", date(2026, 11, 24), [])
    run.note_day_without_pdfs("nacion", date(2026, 11, 28), [])
    assert run.events[0].level == "warning"
    assert run.events[1].level == "info"
    assert run.hard_failures() == []


def test_explained_gap_is_not_reported_twice() -> None:
    run = QualityRun(["caba"], date(2026, 11, 28), date(2026, 11, 28))
    issue = ScrapeIssue("caba", date(2026, 11, 28), None, "info", "sin edición (HTTP 302)")
    run.note_day_without_pdfs("caba", date(2026, 11, 28), [issue])
    assert run.events == []


def test_missing_configured_section_is_a_hard_failure() -> None:
    run = QualityRun(["gba"], date(2026, 11, 24), date(2026, 11, 24))
    run.note_missing_sections(
        "gba",
        date(2026, 11, 24),
        {"primera", "segunda"},
        ["primera", "segunda", "tercera"],
    )
    assert [event.seccion for event in run.events if event.level == "error"] == []
    assert any(event.seccion == "tercera" and event.level == "warning" for event in run.events)

    run.note_missing_sections(
        "nacion",
        date(2026, 11, 24),
        {"primera"},
        ["primera", "segunda"],
    )
    failed = [event for event in run.events if event.level == "error"]
    assert [event.seccion for event in failed] == ["segunda"]
    assert run.hard_failures()


def test_download_error_is_a_hard_failure() -> None:
    run = QualityRun(["nacion"], date(2026, 11, 24), date(2026, 11, 24))
    run.add_scrape_issue(
        ScrapeIssue("nacion", date(2026, 11, 24), "segunda", "error", "timeout")
    )
    assert run.events[0].kind == "download"
    assert run.hard_failures()


def test_unknown_section_still_rejects_zero_items() -> None:
    assert threshold_for("nacion", "no-existe").min_items == 1
    assert threshold_for("caba", "trimestrales").optional is True


def test_write_json_and_duckdb_roundtrip(tmp_path: Path) -> None:
    day = date(2026, 11, 24)
    run = QualityRun(["nacion"], day, day)
    run.add_section(
        provincia="nacion",
        fecha=day,
        seccion="primera",
        items=[],
        n_pages=3,
        pdf_sha256=None,
        pdf_path=None,
    )
    run.add_scrape_issue(ScrapeIssue("nacion", day, None, "error", "date select falló"))
    path = run.write_json(tmp_path)
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["hard_failures"]
    assert payload["sections"][0]["n_items"] == 0
    assert payload["events"][0]["kind"] == "download"

    with Store(tmp_path / "quality.duckdb") as store:
        store.insert_quality_rows(run.run_id, run.store_rows())
        rows = store._con.execute(
            "SELECT kind, level FROM quality ORDER BY kind"
        ).fetchall()
    assert {row[0] for row in rows} == {"event", "section"}


def test_hash_for_is_stable(tmp_path: Path) -> None:
    path = tmp_path / "a.pdf"
    path.write_bytes(b"%PDF-1.4 hello")
    run = QualityRun(["nacion"], date(2026, 11, 24), date(2026, 11, 24))
    digest = run.hash_for(path)
    assert digest == hashlib.sha256(b"%PDF-1.4 hello").hexdigest()
    assert run.hash_for(path) == digest


def test_gba_sections_route_per_item_and_skip_jurisprudencia() -> None:
    assert {"primera", "segunda", "tercera"} <= set(SECTIONS)
    assert classify("gba", "tercera", "", "SUPREMA CORTE", "Fallo ...") == "skip"
    assert classify("gba", "sucesion", "SUCESIONES", "ANA PEREZ", "Lobos ANA PEREZ") == "skip"
    assert classify("gba", "segunda", "", "", "Autos caratulados PEREZ c/ GOMEZ s/ daños y perjuicios") == "edicto_judicial"


def test_orchestrator_does_not_call_llm_for_skipped_items(tmp_path: Path, monkeypatch) -> None:  # noqa: ANN001
    import gaceta.pipeline.orchestrator as orch

    async def boom(*a, **k):  # noqa: ANN002, ANN003
        raise AssertionError("LLM llamado para ítems 'skip'")

    monkeypatch.setattr(orch, "extract_live", boom)
    item = Item(part="", entity="SCBA", body="Fallo", final_line="", from_page=0, to_page=0)
    with Store(tmp_path / "g.duckdb") as store:
        b = store.upsert_boletin("gba", date(2026, 12, 3), "tercera", "x.pdf")
        item_id = store.insert_item_raw(b, item)
        left = asyncio.run(_extract_items(store, [(item_id, item)], "gba", "tercera", 1))
        assert left == 0
        assert store.pending_extraction_items(b) == []


def test_edition_date_from_masthead() -> None:
    text = (
        "Decreto N° 207/2016.\n"
        "Buenos Aires,\n36.038\nNúmero\nAño CXXXIV\n"
        "martes 24 de noviembre de 2026\n"
    )
    assert edition_date_from_text(text) == date(2026, 11, 24)
    assert edition_date_from_text("sin fecha de edición") is None


def _nacion_client(handler: httpx.MockTransport) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=handler)


def test_nacion_rejects_pdf_whose_masthead_is_another_day(tmp_path: Path) -> None:
    pdf = _pdf_with_text("lunes 30 de noviembre de 2026")
    encoded = base64.b64encode(pdf).decode("ascii")

    def handler(request: httpx.Request) -> httpx.Response:
        if "actualizar" in request.url.path:
            return httpx.Response(200, content=b"{}")
        return httpx.Response(200, json={"pdfBase64": encoded})

    async def go() -> list[ScrapeIssue]:
        scraper = NacionScraper()
        async with _nacion_client(httpx.MockTransport(handler)) as client:
            pdfs = await scraper.download_date(date(2026, 11, 24), tmp_path, client)
        assert pdfs == []
        return scraper.issues

    issues = asyncio.run(go())
    assert issues
    assert all(issue.severity == "error" for issue in issues)
    assert all("2026-11-30" in issue.message for issue in issues)
    assert list(tmp_path.rglob("*.pdf")) == []


def test_nacion_empty_payload_is_a_warning_not_a_silent_skip(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"{}", headers={"content-type": "application/json"})

    async def go() -> list[ScrapeIssue]:
        scraper = NacionScraper()
        async with _nacion_client(httpx.MockTransport(handler)) as client:
            pdfs = await scraper.download_date(date(2026, 11, 24), tmp_path, client)
        assert pdfs == []
        return scraper.issues

    issues = asyncio.run(go())
    assert issues
    assert all(issue.severity == "warning" for issue in issues)
    assert all("pdfBase64" in issue.message for issue in issues)


def test_nacion_weekend_http_500_is_no_edition(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if "actualizar" in request.url.path:
            return httpx.Response(200, content=b"{}")
        return httpx.Response(
            500,
            content=b"<html><title>Internal Server Error</title></html>",
            headers={"content-type": "text/html"},
        )

    async def go() -> list[ScrapeIssue]:
        scraper = NacionScraper()
        async with _nacion_client(httpx.MockTransport(handler)) as client:
            pdfs = await scraper.download_date(date(2026, 11, 28), tmp_path, client)
        assert pdfs == []
        return scraper.issues

    issues = asyncio.run(go())
    assert issues
    assert all(issue.severity == "info" for issue in issues)


def test_nacion_keeps_pdf_when_masthead_matches(tmp_path: Path) -> None:
    pdf = _pdf_with_text("martes 24 de noviembre de 2026")
    encoded = base64.b64encode(pdf).decode("ascii")

    def handler(request: httpx.Request) -> httpx.Response:
        if "actualizar" in request.url.path:
            return httpx.Response(200, content=b"{}")
        return httpx.Response(200, json={"pdfBase64": encoded})

    async def go() -> int:
        scraper = NacionScraper()
        async with _nacion_client(httpx.MockTransport(handler)) as client:
            pdfs = await scraper.download_date(date(2026, 11, 24), tmp_path, client)
        assert not any(issue.severity == "error" for issue in scraper.issues)
        return len(pdfs)

    assert asyncio.run(go()) == 3


def test_caba_redirect_to_noexiste_is_not_downloaded(tmp_path: Path) -> None:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return httpx.Response(302, headers={"location": "http://example.test/noexiste.html"})

    async def go() -> list[ScrapeIssue]:
        scraper = CabaScraper()
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(handler),
            follow_redirects=True,
        ) as client:
            pdfs = await scraper.download_date(date(2026, 11, 28), tmp_path, client)
        assert pdfs == []
        return scraper.issues

    issues = asyncio.run(go())
    assert issues[0].severity == "info"
    assert all("noexiste" not in url for url in seen)
    assert list(tmp_path.rglob("*.pdf")) == []


def test_gba_section_link_without_download_attribute(tmp_path: Path) -> None:
    html = """
    <div id="accordion-bulletin">
      <div>
        <h5>BOLETÍN N° 30371 - 30/11/2026</h5>
        <div class="section"><h5>OFICIAL</h5><a href="/secciones/1/ver">ver</a></div>
        <div class="section"><h5>JUDICIAL</h5><a href="/secciones/2/ver">ver</a></div>
        <div class="section"><h5>JURISPRUDENCIA</h5><a href="/secciones/3/ver">ver</a></div>
        <div class="section"><h5>SUPLEMENTO</h5><a href="/secciones/4/ver">ver</a></div>
      </div>
    </div>
    """

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=html)

    async def go() -> tuple[list[str], list[ScrapeIssue]]:
        scraper = GbaScraper()
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            urls = await scraper._pdf_urls(date(2026, 11, 30), client)
        return [seccion for _url, seccion in urls], scraper.issues

    secciones, issues = asyncio.run(go())
    assert secciones == ["primera", "segunda", "tercera", "suplemento"]
    assert issues == []
    assert tmp_path is not None


def test_cordoba_infer_uses_the_link_not_the_rest_of_the_page() -> None:
    html = """<html><body>
      <ul>
        <li><a href="a.pdf">1° Sección: Legislación - Normativas</a></li>
        <li><a href="b.pdf">5° Sección: Municipalidades y Comunas: Legislación - Normativas</a></li>
        <li><a href="c.pdf">descargar</a></li>
      </ul>
      <p>municipalidades judiciales sociedades licitaciones</p>
    </body></html>"""
    anchors = BeautifulSoup(html, "html.parser").find_all("a")
    assert _infer_seccion(anchors[0]) == "legislacion"
    assert _infer_seccion(anchors[1]) == "municipalidades"
    assert _infer_seccion(anchors[2]) == "desconocida"


def test_gba_repeated_judicial_is_kept_as_jurisprudencia() -> None:
    scraper = GbaScraper()
    day = date(2024, 4, 8)
    urls = scraper._rename_repeated(day, [("a", "primera"), ("b", "segunda"), ("c", "segunda")])
    assert urls == [("a", "primera"), ("b", "segunda"), ("c", "tercera")]
    assert [issue.severity for issue in scraper.issues] == ["warning"]


def test_gba_repeated_section_without_a_free_name_is_an_error() -> None:
    scraper = GbaScraper()
    urls = scraper._rename_repeated(
        date(2024, 4, 8), [("a", "segunda"), ("b", "segunda"), ("c", "tercera")]
    )
    assert urls == [("a", "segunda"), ("c", "tercera")]
    assert [issue.severity for issue in scraper.issues] == ["error"]


@pytest.mark.parametrize(("n_items", "n_pages", "level"), [(15, 60, "error"), (15, 4, "warning")])
def test_collapsed_item_count_is_a_hard_failure(n_items: int, n_pages: int, level: str) -> None:
    day = date(2018, 9, 18)
    run = QualityRun(["nacion"], day, day)
    finding = run.add_section(
        provincia="nacion",
        fecha=day,
        seccion="segunda",
        items=[_item(f"E{i}", _long_body()) for i in range(n_items)],
        n_pages=n_pages,
        pdf_sha256=None,
        pdf_path="x.pdf",
    )
    assert finding.level == level
    assert bool(run.hard_failures()) == (level == "error")


def test_missing_gba_supplement_leaves_no_event() -> None:
    day = date(2026, 11, 24)
    run = QualityRun(["gba"], day, day)
    run.note_missing_sections("gba", day, {"primera"}, ["primera", "sucesion", "suplemento"])
    assert run.events == []


@pytest.mark.parametrize(
    "body",
    [
        "Cita y emplaza a los herederos, acreedores y a todos los que se consideren",
        "Cita a herederos y acreedores de PEREZ JUAN",
        "en autos PEREZ JUAN - DECLARATORIA DE HEREDEROS - Expte. 1",
    ],
)
def test_cordoba_succession_wordings_are_not_plain_judicial(body: str) -> None:
    assert classify("cordoba", "judiciales", "JUDICIALES", "X", body) == "edicto_sucesorio"
