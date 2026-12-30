"""Regression + smoke tests for Neuquén StyleProfile (2026)."""

from pathlib import Path

from .conftest import require_fixture
from gaceta.parser import GacetaParser
from gaceta.sources.neuquen import COMPLETO, SECTIONS
from gaceta.sources.registry import get_section

PDF = Path(__file__).parent / "fixtures" / "neuquen" / "2026-05-19-completo.pdf"


def test_neuquen_page_range() -> None:
    section = get_section("neuquen", "completo")
    assert section is not None
    assert section.page_range == range(1, 10)
    assert SECTIONS["completo"].page_range == range(1, 10)


def test_neuquen_item_count() -> None:
    require_fixture(PDF)
    section = SECTIONS["completo"]
    assert section.style is not None and section.page_range is not None
    items = GacetaParser(section.style).split(
        str(PDF), pages=list(section.page_range)
    )
    # STYLEPROFILE_STATUS.md: completo 2026 → 20 items (🟡 known split cases)
    assert 15 <= len(items) <= 30


def test_neuquen_entity_exclude_keeps_labels_out_of_entity() -> None:
    require_fixture(PDF)
    items = GacetaParser(COMPLETO).split(str(PDF), pages=list(range(1, 10)))
    assert items
    # Labels like "Localidad:" / "Objeto:" must not appear as standalone entities
    assert not any(it.entity.rstrip().endswith(":") for it in items)
