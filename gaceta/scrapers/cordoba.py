"""
Scraper for Boletín Oficial de la Provincia de Córdoba.

The site https://boletinoficial.cba.gov.ar uses a WordPress-style URL structure:
  https://boletinoficial.cba.gov.ar/YYYY/MM/DD/

Each day's page lists sections (Legislación, Judiciales, Sociedades, Licitaciones,
Municipalidades) with PDF links.

Implementation:
  1. Fetch the day's index page at /YYYY/MM/DD/
  2. Find all anchor tags pointing to PDF files
  3. Map section names from link text / parent headings to canonical secciones

NOTE: The exact HTML structure must be verified against live pages. Run
    python -m pipeline.scrapers.cordoba --fecha 2026-01-15
to inspect the raw HTML before relying on this scraper.
"""

from __future__ import annotations

import logging
from datetime import date

import httpx
from bs4 import BeautifulSoup
from bs4.element import Tag

from gaceta.sources.cordoba import BASE_URL

from .base import BaseScraper

log = logging.getLogger(__name__)

_SECCION_MAP = {
    "municipalidades": "municipalidades",
    "legislación": "legislacion",
    "legislacion": "legislacion",
    "judiciales": "judiciales",
    "sociedades": "sociedades",
    "licitaciones": "licitaciones",
}


class CordobaScraper(BaseScraper):
    provincia = "cordoba"
    secciones = ["legislacion", "judiciales", "sociedades", "licitaciones", "municipalidades"]

    async def _pdf_urls(
        self, fecha: date, client: httpx.AsyncClient
    ) -> list[tuple[str, str]]:
        day_url = f"{BASE_URL}/{fecha.year}/{fecha.month:02d}/{fecha.day:02d}/"
        try:
            resp = await client.get(day_url, follow_redirects=True)
        except httpx.HTTPError as exc:
            log.error("Córdoba %s: índice falló: %s", fecha, exc)
            self._add_issue(fecha, None, "error", f"índice falló: {exc}")
            return []
        if resp.status_code == 404:
            log.info("Córdoba %s: sin edición (404)", fecha)
            self._add_issue(fecha, None, "info", "sin edición (404)")
            return []
        try:
            resp.raise_for_status()
        except httpx.HTTPError as exc:
            log.error("Córdoba %s: índice HTTP %s: %s", fecha, resp.status_code, exc)
            self._add_issue(fecha, None, "error", f"índice HTTP {resp.status_code}")
            return []

        soup = BeautifulSoup(resp.text, "html.parser")
        urls: list[tuple[str, str]] = []

        for anchor in soup.find_all("a", href=True):
            if not isinstance(anchor, Tag):
                continue
            href_raw = anchor.get("href")
            if not isinstance(href_raw, str):
                continue
            href = href_raw
            if not href.lower().endswith(".pdf"):
                continue
            if not href.startswith("http"):
                href = BASE_URL + href

            seccion = _infer_seccion(anchor)
            if seccion == "desconocida":
                log.warning("Córdoba %s: PDF sin sección reconocida: %s", fecha, href)
                self._add_issue(fecha, None, "warning", f"PDF sin sección reconocida: {href}")
            urls.append((href, seccion))

        if not urls:
            log.warning("Córdoba %s: la página no tiene enlaces PDF", fecha)
            self._add_issue(fecha, None, "warning", "página sin enlaces PDF")
        return urls


def _infer_seccion(anchor: Tag) -> str:
    """Name the section from the link text, then from its own list item.

    Walking every ancestor used to match the first section name anywhere on
    the page (the ``<body>`` contains all of them), so a link whose own text
    did not match was labeled ``municipalidades``.
    """
    text = anchor.get_text(strip=True).lower()
    for key, val in _SECCION_MAP.items():
        if key in text:
            return val

    parent = anchor.parent
    if isinstance(parent, Tag) and parent.name in {"li", "td", "div", "p"}:
        parent_text = parent.get_text(strip=True).lower()
        for key, val in _SECCION_MAP.items():
            if key in parent_text:
                return val

    return "desconocida"
