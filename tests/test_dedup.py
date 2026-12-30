"""Dedup de republicaciones: un aviso repetido no se paga dos veces."""

from __future__ import annotations

import asyncio
from datetime import date
from pathlib import Path

import pytest

import gaceta.sources  # noqa: F401  # isort: skip
from gaceta.extraction import ExtractionOutcome, ExtractionSettings
from gaceta.extraction.dedup import content_key
from gaceta.parser.schemas import Item
from gaceta.pipeline import orchestrator
from gaceta.pipeline.store import Store

BODY = "El Juzgado Nº 3 cita y emplaza a herederos de JUAN PÉREZ, DNI 20.111.222."


def _key(body: str | None, entity: str = "X S.A.", prov: str = "gba", tipo: str = "edicto_judicial") -> str | None:
    return content_key(prov, tipo, entity, body)


@pytest.mark.parametrize(
    "other",
    [
        BODY + " nov. 26 v. dic. 2",
        BODY + "\ne. 24/11/2026 N° 88123/26 v. 26/11/2026",
        "POR 3 DÍAS - " + BODY,
        BODY.replace("emplaza", "empla\u00ad\nza"),
        BODY.replace(" ", "\n").upper(),
    ],
)
def test_same_notice_same_key(other: str) -> None:
    assert _key(other) == _key(BODY)


@pytest.mark.parametrize(
    "other",
    [
        BODY.replace("20.111.222", "20.111.223"),
        BODY.replace("JUAN", "JUANA"),
        BODY + " Publíquese hasta el 30/11/2026.",
        # Un sello en el medio no borra lo que sigue: ahí puede haber otro aviso.
        BODY + " e. 24/11/2026 " + "Otro aviso con contenido propio. " * 5,
    ],
)
def test_different_content_different_key(other: str) -> None:
    assert _key(other) != _key(BODY)


def test_key_depends_on_entity_type_and_jurisdiction() -> None:
    keys = {_key(BODY), _key(BODY, entity="Y S.A."), _key(BODY, prov="caba"), _key(BODY, tipo="licitacion")}
    assert len(keys) == 4


def test_empty_body_is_never_deduplicated() -> None:
    assert _key("") is None
    assert _key(None) is None
    assert _key(" \n ") is None


def _extract(store: Store, day: date, monkeypatch: pytest.MonkeyPatch, *, fail: bool = False) -> tuple[list[str], str]:
    """Guarda un boletín con BODY, corre la extracción; devuelve (ids enviados al LLM, id del ítem)."""
    sent: list[str] = []

    async def fake_live(inputs, model, **kw):  # noqa: ANN001, ANN003, ANN202
        sent.extend(i.item_id for i in inputs)
        return [
            ExtractionOutcome(
                i.item_id, i.item_type, "edicto_judicial", "stub", "error" if fail else "ok",
                output=None if fail else {"tipo_ok": True}, usage={}, mode="live",
                error="503" if fail else None, transient=fail,
            )
            for i in inputs
        ]

    monkeypatch.setattr(orchestrator, "extract_live", fake_live)
    bid = store.upsert_boletin("gba", day, "segunda")
    pending = store.pending_extraction_items(bid)
    if not pending:
        item = Item(part="EDICTOS", entity="X", body=BODY, final_line="", from_page=0, to_page=0)
        pending = [(store.insert_item_raw(bid, item), item)]
    asyncio.run(
        orchestrator._extract_items(
            store, pending, "gba", "segunda", 1, fecha=day, settings=ExtractionSettings(model="stub")
        )
    )
    return sent, pending[0][0]


def test_republication_is_not_sent_and_points_to_original(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with Store(tmp_path / "g.duckdb") as store:
        sent1, first = _extract(store, date(2026, 12, 1), monkeypatch)
        sent2, second = _extract(store, date(2026, 12, 2), monkeypatch)
        assert sent1 == [first]
        assert sent2 == []
        rows = store.connection.execute(
            "SELECT item_id, canonical_item_id FROM v_publicaciones ORDER BY fecha"
        ).fetchall()
        assert rows == [(first, first), (second, first)]


def test_original_is_retried_after_transient_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with Store(tmp_path / "g.duckdb") as store:
        sent, first = _extract(store, date(2026, 12, 1), monkeypatch, fail=True)
        assert sent == [first]
        again, same = _extract(store, date(2026, 12, 1), monkeypatch)
        assert (again, same) == ([first], first)
