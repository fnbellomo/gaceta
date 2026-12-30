"""Regression + smoke tests for Córdoba StyleProfiles (2026)."""

from pathlib import Path

from .conftest import require_fixture
from gaceta.parser import GacetaParser
from gaceta.sources.cordoba import (
    JUDICIALES,
    LEGISLACION,
    LICITACIONES,
    MUNICIPALIDADES,
    SOCIEDADES,
)

FIXTURES = Path(__file__).parent / "fixtures" / "cordoba"


def _pdf(filename: str) -> Path:
    return require_fixture(FIXTURES / filename)


def test_cordoba_sociedades_item_count() -> None:
    items = GacetaParser(SOCIEDADES).split(str(_pdf("2026-05-20-sociedades.pdf")))
    assert 100 <= len(items) <= 130  # STATUS: 114


def test_cordoba_judiciales_item_count() -> None:
    items = GacetaParser(JUDICIALES).split(str(_pdf("2026-05-20-judiciales.pdf")))
    assert 200 <= len(items) <= 250  # STATUS: 221


def test_cordoba_judiciales_entity_from_body() -> None:
    """Bug: entity used to be 100% truncated first-line placeholders."""
    items = GacetaParser(JUDICIALES).split(str(_pdf("2026-05-20-judiciales.pdf")))
    assert items
    # At least some entities should be longer/different than a truncated opener
    assert any(len(it.entity) > 40 or " " in it.entity for it in items)


def test_cordoba_licitaciones_item_count() -> None:
    items = GacetaParser(LICITACIONES).split(str(_pdf("2026-05-20-licitaciones.pdf")))
    assert 35 <= len(items) <= 60  # STATUS: 46


def test_cordoba_municipalidades_item_count() -> None:
    items = GacetaParser(MUNICIPALIDADES).split(
        str(_pdf("2026-05-20-municipalidades.pdf"))
    )
    assert 10 <= len(items) <= 25  # STATUS: 15


def test_cordoba_legislacion_item_count() -> None:
    items = GacetaParser(LEGISLACION).split(str(_pdf("2026-05-20-legislacion.pdf")))
    assert 5 <= len(items) <= 20  # STATUS: 10


def test_cordoba_fdo_pattern_does_not_swallow_next_act() -> None:
    """Fase 3.1: FDO. pattern must be length-bounded."""
    items = GacetaParser(LEGISLACION).split(str(_pdf("2026-05-20-legislacion.pdf")))
    for it in items:
        if it.final_line.upper().startswith("FDO"):
            assert len(it.final_line) <= 160
