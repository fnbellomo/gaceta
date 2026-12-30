"""Old layouts (2014-2018): profile chosen by date, stream order, notice markers.

Fixtures are 1-3 page cuts of real editions, in tests/fixtures/historic.
"""

import re
from datetime import date
from pathlib import Path

import pymupdf
import pytest

from .conftest import require_fixture
from gaceta.parser import GacetaParser
from gaceta.parser.schemas import Item
from gaceta.sources.config import Era, SectionConfig
from gaceta.sources.registry import get_section

FIXTURES = Path(__file__).parent / "fixtures" / "historic"


def _parse(name: str) -> list[Item]:
    provincia, year, month, day, seccion = name.split("-")
    fecha = date(int(year), int(month), int(day))
    style = get_section(provincia, seccion).style_for(fecha)
    return GacetaParser(style).split(require_fixture(FIXTURES / f"{name}.pdf"))


@pytest.mark.parametrize(
    "name",
    ["nacion-2014-09-16-segunda", "nacion-2016-04-08-tercera", "nacion-2018-09-18-segunda"],
)
def test_nacion_has_one_item_per_marker(name: str) -> None:
    with pymupdf.open(require_fixture(FIXTURES / f"{name}.pdf")) as doc:
        text = "".join(page.get_text() for page in doc)
    expected = len(set(re.findall(r"#\s*I\s*(\d+)", text)))
    items = _parse(name)
    assert len(items) == expected > 10
    assert not any("#I" in i.body or "#F" in i.body for i in items)


def test_nacion_columns_do_not_mix_notices() -> None:
    """A notice crossed with its neighbour carries the neighbour's seal too."""
    seal = re.compile(r"\be\. \d{2}/\d{2}/\d{4} N[º°]")
    for item in _parse("nacion-2014-09-16-segunda"):
        assert len(seal.findall(f"{item.body}\n{item.final_line}")) <= 1


def test_gba_sucesion_keeps_each_causante_with_its_own_court() -> None:
    items = _parse("gba-2014-09-16-sucesion")
    by_name = {i.entity: i.body for i in items}
    assert len(items) == 71
    assert "Paoletti" in by_name["ANGELA AMALIA SUAREZ"]
    assert "Mazzeo" in by_name["WALTER HORACIO MAGLIONE"]
    assert "Mazzeo" not in by_name["ANGELA AMALIA SUAREZ"]


def test_cordoba_sociedades_split_on_one_day_seal() -> None:
    items = _parse("cordoba-2014-10-08-sociedades")
    assert [i.entity for i in items[:2]] == ["FRUTTY EXPRESS S.R.L.", "ITEVECO  S.A."]
    assert items[0].final_line.startswith("N° 25539")
    assert max(len(i.body) for i in items) < 10_000


@pytest.mark.parametrize(
    ("name", "count"),
    [
        ("gba-2014-09-16-primera", 13),
        ("gba-2018-10-08-segunda", 8),
        ("cordoba-2014-09-16-judiciales", 23),
    ],
)
def test_historic_item_count(name: str, count: int) -> None:
    assert len(_parse(name)) == count


def test_style_for_picks_the_era_by_date() -> None:
    old, mid, new = (get_section("nacion", s).style for s in ("primera", "segunda", "tercera"))
    section = SectionConfig(
        style=new, eras=(Era(date(2017, 9, 1), old), Era(date(2025, 6, 1), mid))
    )
    assert section.style_for(date(2014, 1, 1)) is old
    assert section.style_for(date(2017, 8, 31)) is old
    assert section.style_for(date(2017, 9, 1)) is mid
    assert section.style_for(date(2025, 6, 1)) is new


def test_eras_must_be_in_order() -> None:
    style = get_section("nacion", "primera").style
    with pytest.raises(ValueError):
        SectionConfig(
            style=style, eras=(Era(date(2025, 6, 1), style), Era(date(2017, 9, 1), style))
        )


def test_current_editions_keep_the_calibrated_profile() -> None:
    for provincia in ("nacion", "gba", "cordoba"):
        section = get_section(provincia, "primera" if provincia != "cordoba" else "judiciales")
        assert section.style_for(date(2026, 12, 1)) is section.style


def test_nacion_transition_year_is_decided_by_the_masthead() -> None:
    """The item count is right with either profile; only `part` gives it away."""
    section = get_section("nacion", "segunda")
    pdf = require_fixture(FIXTURES / "nacion-2025-04-08-segunda.pdf")
    style = section.style_for(date(2024, 12, 2), pdf)
    assert style is section.style
    assert {i.part for i in GacetaParser(style).split(pdf)} == {"SOCIEDADES ANÓNIMAS"}

    old = require_fixture(FIXTURES / "nacion-2018-09-18-segunda.pdf")
    assert section.style_for(date(2024, 12, 2), old) is section.eras[1].style
