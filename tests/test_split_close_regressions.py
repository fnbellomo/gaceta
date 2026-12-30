"""Regresiones del cierre descarga+split (2026-12).

Bordes de perfiles (masthead de Córdoba, colofón de GBA, hojas finales de CABA),
CABA trimestrales en el layout vigente y el listado de GBA filtrado por fecha.
"""

import asyncio
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

import gaceta.sources  # noqa: F401  # isort: skip
from gaceta.parser import GacetaParser
from gaceta.scrapers.gba import GbaScraper
from gaceta.sources import caba, cordoba, gba
from gaceta.sources.caba import _detect_ranges, _trailer_start

FIX = Path(__file__).parent / "fixtures"
LIVE_DIR = Path(__file__).parents[1] / "data" / "caba" / "2026" / "11"
LIVE_CABA = LIVE_DIR / "2026-11-27-decretos.pdf"
LIVE_CABA_BUNDLE = LIVE_DIR / "2026-11-24-decretos.pdf"


@pytest.mark.parametrize(
    ("name", "profile"),
    [
        ("judiciales", cordoba.JUDICIALES),
        ("sociedades", cordoba.SOCIEDADES),
        ("licitaciones", cordoba.LICITACIONES),
        ("legislacion", cordoba.LEGISLACION),
        ("municipalidades", cordoba.MUNICIPALIDADES),
    ],
)
def test_cordoba_masthead_is_not_an_item(name: str, profile) -> None:
    items = GacetaParser(profile).split(str(FIX / "cordoba" / f"2026-05-20-{name}.pdf"))
    assert items
    for it in items:
        assert "boletinofi" not in it.entity.lower().replace(" ", "")
        assert "<br>" not in it.entity
    assert "SUMARIO" not in items[0].body[:300]


def test_cordoba_masthead_pattern() -> None:
    pat = cordoba.JUDICIALES.table_exclude_pattern
    assert pat is not None
    assert pat.search("|MARTES<br>http://boletinofi cial .cba .gov .ar<br>Email|")
    assert not pat.search("| Monto | $ 1.000 |")


@pytest.mark.parametrize(
    ("name", "profile"),
    [("primera", gba.PRIMERA), ("segunda", gba.SEGUNDA), ("tercera", gba.TERCERA)],
)
def test_gba_colophon_not_in_items(name: str, profile) -> None:
    items = GacetaParser(profile).split(str(FIX / "gba" / f"2026-05-20-{name}.pdf"))
    assert items
    for it in items:
        assert "Subsecretaría Legal y Técnica" not in it.body
        assert "Nosotros hacemos el" not in it.body
        assert "DEPARTAMENTO DE EDICIÓN Y PUBLICACIÓN" not in it.body


def _span(font: str, size: float, color: int, text: str = "x") -> SimpleNamespace:
    return SimpleNamespace(font=font, size=size, color=color, text=text)


def test_gba_colophon_filter_unit() -> None:
    f = gba._gba_colophon_filter
    assert f(_span("EncodeSans-Regular", 8.2, 0, "SECRETARÍA GENERAL"), 0)
    assert f(_span("EncodeSans-Regular", 9.8, 0, "Agustina Garra"), 0)
    assert f(_span("EncodeSans-Bold", 12.0, 0, "Dr. Diego G. Martinez"), 0)
    assert not f(_span("EncodeSans-Bold", 18.0, 4043464, "RESOLUCIONES"), 0)
    assert not f(_span("Helvetica", 8.2, 0, "Secretaría General"), 0)
    assert not f(_span("EncodeSans-Regular", 11.2, 4043464, "VALOR DEL JUS >"), 0)


def test_caba_trailer_start_synthetic() -> None:
    colofon = "5091-7549\nJefe de Gobierno\nJorge Macri\nLEY Nº 2.739\nLa publicación del Boletín Oficial\n"
    firmas = "GOBIERNO DE LA CIUDAD\nHoja Adicional de Firmas\nBoletín Oficial\n"
    assert _trailer_start(["toc", "a", "b", colofon, firmas], 1) == 3
    assert _trailer_start(["toc", "a", "b"], 1) == 3
    # a body page that merely mentions the Boletín is not a trailer
    assert _trailer_start(["toc", "a", "Publíquese en el Boletín Oficial"], 1) == 3
    # never eats below the content start
    assert _trailer_start(["toc", firmas], 1) == 1


def test_caba_no_signature_item_in_last_section() -> None:
    pdf = FIX / "caba" / "2026-05-20-completo.pdf"
    ranges = _detect_ranges(pdf)
    for seccion, rng in ranges.items():
        items = GacetaParser(caba.SECTIONS[seccion].style).split(str(pdf), pages=list(rng))
        for it in items:
            assert it.entity.strip() != "Boletín Oficial"
            assert "Hoja Adicional de Firmas" not in it.body


def test_caba_trimestral_filter_unit() -> None:
    f = caba._caba_trimestral_span_filter
    title = ("Helvetica-Bold", 16.0, 16777215)
    assert f(_span(*title, "Trimestrales "), 0)
    assert f(_span(*title, "Trimestral de contratos s/Ley de Presupuesto "), 0)
    assert f(_span(*title, "Rectificación "), 0)
    assert not f(_span(*title, "Vicejefatura de Gobierno "), 0)
    assert not f(_span("Arial,Bold", 11.0, 0, "Trimestre N.° 3/26"), 0)
    assert f(_span("Helvetica", 6.0, 0, "Página 530"), 0)
    assert f(_span("Arial", 11.0, 16777215, " "), 0)


@pytest.mark.skipif(not LIVE_CABA.exists(), reason="PDF vivo 2026-11-27 no descargado")
def test_caba_trimestrales_live_layout() -> None:
    rng = _detect_ranges(LIVE_CABA)["trimestrales"]
    items = GacetaParser(caba.TRIMESTRALES).split(str(LIVE_CABA), pages=list(rng))
    assert len(items) == 2
    assert all(it.entity.strip() == "Vicejefatura de Gobierno" for it in items)
    assert "Trimestre N.° 3/26" in items[0].body
    assert "Rectificación Trimestre" in items[1].body


_GBA_HTML = """<div id="accordion-bulletin"><div class="panel"><div class="panel-heading">
<h5 class="panel-title">BOLETÍN N° 30339 - 09/10/2026</h5></div><div class="panel-collapse">
<div class="panel-body"><div class="section"><h5 class="body-title">OFICIAL</h5>
<div><a href="/secciones/1/ver">v</a></div></div><div class="section">
<h5 class="body-title">JUDICIAL</h5><div><a href="/secciones/2/ver">v</a></div></div>
</div></div></div></div>"""


def _run_gba(fecha: date, html: str) -> tuple[list[tuple[str, str]], list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, text=html)

    async def go() -> list[tuple[str, str]]:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await GbaScraper()._pdf_urls(fecha, client)

    return asyncio.run(go()), seen


def test_gba_listing_filtered_by_date() -> None:
    urls, seen = _run_gba(date(2026, 10, 9), _GBA_HTML)
    assert seen[0].url.params["q[date_gteq]"] == "2026-10-09"
    assert seen[0].url.params["q[date_lteq]"] == "2026-10-09"
    assert urls == [
        (gba.BASE_URL + "/secciones/1/ver", "primera"),
        (gba.BASE_URL + "/secciones/2/ver", "segunda"),
    ]


def test_gba_listing_date_absent() -> None:
    urls, _ = _run_gba(date(2026, 10, 10), _GBA_HTML)
    assert urls == []


def test_caba_cover_page_detection() -> None:
    # PDF text uses the "ﬁ" ligature; NFKC folds it.
    assert caba._is_cover_page("Boletín Oﬁcial - Publicación oﬁcial - Ordenanza N° 33.701")
    assert not caba._is_cover_page("Sumario\nPoder Ejecutivo")
    assert not caba._is_cover_page("Publíquese en el Boletín Oficial")


@pytest.mark.skipif(not LIVE_CABA_BUNDLE.exists(), reason="PDF vivo 2026-11-24 no descargado")
def test_caba_bundled_extra_edition_skipped() -> None:
    # 2026-11-24 = BO-7500 (págs 0-6) + BO-7499 (cover p7, sumario p8-27).
    ranges = _detect_ranges(LIVE_CABA_BUNDLE)
    assert ranges["decretos"].start == 28
