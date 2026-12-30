"""Regression + smoke tests for GBA StyleProfiles (2026)."""

from pathlib import Path

from .conftest import require_fixture
from gaceta.parser import GacetaParser
from gaceta.sources.gba import PRIMERA, SEGUNDA, TERCERA

FIXTURES = Path(__file__).parent / "fixtures" / "gba"


def _pdf(filename: str) -> Path:
    return require_fixture(FIXTURES / filename)


def test_gba_judicial_item_count() -> None:
    pdf = _pdf("2026-05-20-segunda.pdf")
    items = GacetaParser(SEGUNDA).split(str(pdf))
    # STYLEPROFILE_STATUS.md: judicial/segunda 2026 → 443 items
    assert 400 <= len(items) <= 500


def test_gba_jurisprudencia_item_count() -> None:
    pdf = _pdf("2026-05-20-tercera.pdf")
    items = GacetaParser(TERCERA).split(str(pdf))
    # STYLEPROFILE_STATUS.md: jurisprudencia/tercera 2026 → 2 items
    assert len(items) == 2


def test_gba_oficial_item_count() -> None:
    pdf = _pdf("2026-05-20-primera.pdf")
    items = GacetaParser(PRIMERA).split(str(pdf))
    # 227 until 2026-12: untitled notices (TRANSFERENCIAS, VARIOS) were lost.
    assert len(items) == 256
    assert sum(i.part == "TRANSFERENCIAS" for i in items) > 10
    # Bug 3.3 / GBA oficial: no empty bodies from greedy final_line
    assert all(it.body.strip() for it in items)


def test_gba_judicial_entity_from_body_not_just_placeholder() -> None:
    pdf = _pdf("2026-05-20-segunda.pdf")
    items = GacetaParser(SEGUNDA).split(str(pdf))
    # Most entities should be real names, not truncated "POR N DIAS - …"
    improved = sum(1 for it in items if not it.entity.upper().startswith("POR "))
    assert improved / len(items) > 0.5
