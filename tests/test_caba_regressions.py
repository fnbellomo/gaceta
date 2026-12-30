"""Regression + smoke tests for CABA dynamic page_range detection.

Ranges used to be a frozen constant calibrated against one edition
(2026-05-20, 705 pages). QA against a live week (2026-07-20..27) found real
editions ranging 497-812+ pages, which broke most of that week's parsing
(`page X not in document`, or sections silently starved because the
boundary drifted). `_detect_ranges` in gaceta/sources/caba.py replaces the
constant with per-PDF content detection; see its docstring for the method.
"""

from pathlib import Path

import pytest

from .conftest import require_fixture
from gaceta.parser import GacetaParser
from gaceta.sources.caba import SECTIONS, _detect_ranges
from gaceta.sources.registry import get_section, style_profiles

FIXTURES = Path(__file__).parent / "fixtures" / "caba"


def _pdf(filename: str) -> Path:
    return FIXTURES / filename


PDF = _pdf("2026-05-20-completo.pdf")

# Expected item counts for PDF, computed from the *corrected* ranges below.
# licitaciones/notificaciones shrank/grew vs the old frozen calibration
# (54-92 / 65) because the old boundary between them (654) was off by five
# pages from where "Edictos Oficiales" (=notificaciones) actually starts (649).
_EXPECTED: dict[str, tuple[int, int]] = {
    "decretos": (263, 263),
    "trimestrales": (1, 1),
    "comunicados": (81, 81),
    "licitaciones": (51, 51),
    "notificaciones": (68, 68),
    "edictos": (5, 5),  # 6th was the colophon/signature sheet "Boletín Oficial"
}

_EXPECTED_RANGES = {
    "decretos": range(29, 510),
    "trimestrales": range(510, 511),
    "comunicados": range(511, 602),
    "licitaciones": range(602, 649),
    "notificaciones": range(649, 701),
    # 703-704 are the colophon and GEDO signature sheet, not edictos.
    "edictos": range(701, 703),
}


def test_detect_ranges_matches_known_boundaries() -> None:
    require_fixture(PDF)
    detected = _detect_ranges(PDF)
    assert detected == _EXPECTED_RANGES


@pytest.mark.parametrize("seccion", list(_EXPECTED))
def test_caba_page_range_detector_wired(seccion: str) -> None:
    require_fixture(PDF)
    section = get_section("caba", seccion)
    assert section is not None
    assert section.page_range_detector is not None
    assert section.page_range_detector(PDF) == _EXPECTED_RANGES[seccion]
    assert section.style is not None
    assert section.style.default_section is not None


@pytest.mark.parametrize("seccion", list(_EXPECTED))
def test_caba_section_item_count(seccion: str) -> None:
    require_fixture(PDF)
    section = SECTIONS[seccion]
    assert section.style is not None and section.page_range_detector is not None
    pages = list(section.page_range_detector(PDF))
    items = GacetaParser(section.style).split(str(PDF), pages=pages)
    lo, hi = _EXPECTED[seccion]
    assert lo <= len(items) <= hi, f"{seccion}: got {len(items)}, expected {lo}-{hi}"


@pytest.mark.parametrize(
    "fname",
    [
        "2026-07-20-decretos.pdf",
        "2026-07-21-decretos.pdf",
        "2026-07-22-decretos.pdf",
        "2026-07-23-decretos.pdf",
        "2026-07-24-decretos.pdf",
    ],
)
def test_caba_detection_generalizes_across_live_week(fname: str) -> None:
    """The whole point of dynamic detection: unlike the old frozen page_range,
    it must not error or starve a section on editions with a different page
    count than the calibration PDF."""
    pdf = require_fixture(_pdf(fname))
    ranges = _detect_ranges(pdf)
    assert "decretos" in ranges and len(ranges["decretos"]) > 0

    for seccion in ("comunicados", "licitaciones", "notificaciones", "edictos"):
        assert seccion in ranges, f"{fname}: {seccion} not found"
        section = SECTIONS[seccion]
        assert section.style is not None
        items = GacetaParser(section.style).split(str(pdf), pages=list(ranges[seccion]))
        assert len(items) > 0, f"{fname}: {seccion} parsed to 0 items"


def test_caba_six_sections_in_registry() -> None:
    profiles = style_profiles()
    for seccion in _EXPECTED:
        assert ("caba", seccion) in profiles
    assert ("caba", "completo") not in profiles


def test_caba_default_section_required_for_headerless() -> None:
    """headers={} — every CABA profile must set default_section (Fase 1.2)."""
    for seccion, section in SECTIONS.items():
        assert section.style is not None
        if seccion != "trimestrales":
            # trimestrales keys its entity off the organism title (H4, white
            # Helvetica-Bold 16); see gaceta/sources/caba.py.
            assert section.style.headers == {}
        assert section.style.default_section, seccion
