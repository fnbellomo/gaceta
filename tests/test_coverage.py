"""No text of the PDF may be lost without notice (gaceta/pipeline/coverage.py).

Fixtures are 1-5 page cuts of editions that were losing whole notices with
normal item counts.
"""

import re
from collections import Counter
from datetime import date
from pathlib import Path

import pytest

from .conftest import require_fixture
from gaceta.parser import GacetaParser
from gaceta.parser.schemas import Item
from gaceta.pipeline.coverage import Coverage, LostRun, measure_coverage
from gaceta.pipeline.quality import QualityRun, threshold_for
from gaceta.sources.registry import get_section

FIXTURES = Path(__file__).parent / "fixtures" / "coverage"
DAY = date(2026, 12, 4)


def _split(name: str) -> tuple[list[Item], Coverage]:
    provincia, year, month, day, seccion = name.split("-")
    pdf = require_fixture(FIXTURES / f"{name}.pdf")
    style = get_section(provincia, seccion).style_for(date(int(year), int(month), int(day)))
    items = GacetaParser(style).split(pdf)
    ignore = threshold_for(provincia, seccion).not_a_notice
    return items, measure_coverage(pdf, items, style, ignore=ignore)


@pytest.mark.parametrize(
    "name",
    [
        "gba-2026-12-04-primera",
        "cordoba-2026-12-04-legislacion",
        "cordoba-2026-12-04-sociedades",
        "cordoba-2022-04-08-municipalidades",
        "cordoba-2017-04-10-municipalidades",
        "cordoba-2026-12-04-municipalidades",
        "nacion-2024-04-08-segunda",
        "gba-2026-12-04-segunda",  # court duty rosters: not notices
    ],
)
def test_nothing_is_lost(name: str) -> None:
    _items, coverage = _split(name)
    assert coverage.lost_runs == []


def test_gba_untitled_notices_are_one_item_each() -> None:
    items, _ = _split("gba-2026-12-04-primera")
    assert Counter(i.part for i in items)["TRANSFERENCIAS"] == 26
    transfers = [i for i in items if i.part == "TRANSFERENCIAS"]
    assert all(i.body.count("POR 5 D") <= 1 for i in transfers)
    assert any("PONCE" in i.entity for i in transfers)


def test_gba_titled_notice_is_not_cut_at_its_opening_line() -> None:
    items, _ = _split("gba-2026-12-04-primera")
    notice = next(i for i in items if i.entity.startswith("PRODUCTORES FRUT"))
    assert re.match(r"CONVOCATORIA\nPOR \d+ D[ÍI]AS? - ", notice.body)


def test_cordoba_first_act_under_the_cover_is_kept() -> None:
    items, _ = _split("cordoba-2026-12-04-legislacion")
    assert "Resolución N° 522" in items[0].entity
    assert "SUMARIO" not in items[0].body and "....." not in items[0].body


def test_title_sharing_a_box_with_the_page_header_keeps_its_place() -> None:
    """VILLA DEL ROSARIO sorted last on its page and cut its own ordinance."""
    items, _ = _split("cordoba-2022-04-08-municipalidades")
    ordinance = next(i for i in items if "1635-A-2022" in i.entity)
    assert ordinance.part == "VILLA DEL ROSARIO"
    assert ordinance.to_page == 2


def test_bands_do_not_mix_municipalities() -> None:
    """Text can be complete and still sit in the wrong notice."""
    items, _ = _split("cordoba-2026-12-04-municipalidades")
    assert len(items) == 7
    assert all(i.final_line for i in items)
    unquillo = next(i for i in items if i.part == "UNQUILLO")
    assert "DNRPA" in unquillo.body
    assert not any("DNRPA" in i.body for i in items if i is not unquillo)


def test_bands_per_notice_in_2017() -> None:
    items, _ = _split("cordoba-2017-04-10-municipalidades")
    decree = next(i for i in items if "14/17" in i.entity)
    assert "Moda Nahiara" in decree.body
    assert decree.final_line.startswith("1 día - Nº 94523")


def test_nacion_succession_tables_have_no_markers_and_are_kept() -> None:
    items, _ = _split("nacion-2024-04-08-segunda")
    tables = [i for i in items if i.part == "SUCESIONES"]
    assert len(tables) == 2
    assert all(i.final_line.startswith("e. ") and "UNICA" in i.body for i in tables)


def test_a_missing_item_is_reported() -> None:
    pdf = require_fixture(FIXTURES / "gba-2026-12-04-primera.pdf")
    items, _ = _split("gba-2026-12-04-primera")
    style = get_section("gba", "primera").style
    longest = max(items, key=lambda i: len(i.body))
    coverage = measure_coverage(pdf, [i for i in items if i is not longest], style)
    assert len(coverage.lost_runs) == 1


@pytest.mark.parametrize(("chars", "level"), [(400, "warning"), (5000, "error")])
def test_lost_text_level(chars: int, level: str) -> None:
    run = QualityRun(["gba"], DAY, DAY)
    item = Item(part="", entity="X", body="x" * 200, final_line="", from_page=0, to_page=0)
    finding = run.add_section(
        provincia="gba",
        fecha=DAY,
        seccion="primera",
        items=[item] * 200,
        n_pages=100,
        pdf_sha256=None,
        pdf_path=None,
        coverage=Coverage(100_000, [LostRun(90, chars, "POR 5 DÍAS - Ituzaingó")]),
    )
    assert finding.level == level
    assert "pág. 91" in finding.messages[0]
