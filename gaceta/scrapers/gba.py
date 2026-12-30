"""
Scraper for Boletín Oficial de la Provincia de Buenos Aires (GBA).

The site https://boletinoficial.gba.gob.ar/ediciones-anteriores exposes an
accordion of past editions. Each edition has multiple sections with download links.

Unlike CABA/Nación, GBA does not have predictable URL patterns — we must scrape
the listing HTML to discover the PDF URLs for each date.

Implementation:
  1. Fetch the ediciones-anteriores page
  2. Parse the accordion to find the edition matching the target date
  3. Extract per-section PDF hrefs

Backfill: the listing accepts a date filter (q[date_gteq] / q[date_lteq],
ISO dates; the site's own "Filtrar" form). Each date is requested filtered to
itself, so any past date is reachable, not only the ~5 editions on page 1.
"""

from __future__ import annotations

from datetime import date
import logging

import httpx
from bs4 import BeautifulSoup

from gaceta.sources.gba import BASE_URL, LIST_URL

from .base import BaseScraper

log = logging.getLogger(__name__)

# GBA date format in the HTML: "Nro. XXXX - DD/MM/YYYY"
_MONTH_MAP = {
    "enero": 1, "febrero": 2, "marzo": 3, "abril": 4,
    "mayo": 5, "junio": 6, "julio": 7, "agosto": 8,
    "septiembre": 9, "octubre": 10, "noviembre": 11, "diciembre": 12,
}


def _parse_gba_date(text: str) -> date | None:
    """Parse 'Nro. 1234 - 15/04/2026' or '15 de abril de 2026' into a date."""
    text = text.strip()
    # Format: "Nro. XXXX - DD/MM/YYYY"
    if " - " in text:
        date_part = text.split(" - ", 1)[-1].strip()
        parts = date_part.split("/")
        if len(parts) == 3:
            try:
                return date(int(parts[2]), int(parts[1]), int(parts[0]))
            except ValueError:
                pass
    return None


class GbaScraper(BaseScraper):
    provincia = "gba"
    secciones = [
        "primera",
        "segunda",
        "tercera",
        "sucesion",
        "suplemento",
        "suplemento_1",
        "suplemento_2",
    ]

    async def _pdf_urls(
        self, fecha: date, client: httpx.AsyncClient
    ) -> list[tuple[str, str]]:
        try:
            # Unfiltered, page 1 only shows the last 5 editions: dates older than
            # that came back empty. Filter the listing to the requested date.
            resp = await client.get(
                LIST_URL,
                params={"q[date_gteq]": fecha.isoformat(), "q[date_lteq]": fecha.isoformat()},
                follow_redirects=True,
            )
            resp.raise_for_status()
        except httpx.HTTPError as exc:
            log.error("GBA %s: listado falló: %s", fecha, exc)
            self._add_issue(fecha, None, "error", f"listado falló: {exc}")
            return []

        soup = BeautifulSoup(resp.text, "html.parser")
        accordion = soup.find("div", id="accordion-bulletin")
        if not accordion:
            log.error("GBA %s: el listado no tiene #accordion-bulletin", fecha)
            self._add_issue(fecha, None, "error", "listado sin #accordion-bulletin")
            return []

        available: list[str] = []
        for edition_div in accordion.find_all("div", recursive=False):
            heading = edition_div.find("h5")
            if not heading:
                continue
            edition_date = _parse_gba_date(heading.get_text())
            if edition_date is not None:
                available.append(edition_date.isoformat())
            if edition_date != fecha:
                continue

            urls: list[tuple[str, str]] = []
            for section_div in edition_div.find_all("div", class_="section"):
                section_h5 = section_div.find("h5")
                section_name = (
                    section_h5.get_text(strip=True).lower() if section_h5 else "desconocida"
                )
                # The listing used to expose <a download>. It now links to
                # /secciones/{id}/ver, which responds Content-Type: application/pdf
                # and has no download attribute. Requiring download= dropped
                # every edition.
                anchor = section_div.find("a", href=True)
                if anchor is None or not anchor.get("href"):
                    log.warning("GBA %s %s: sección sin enlace", fecha, section_name)
                    self._add_issue(fecha, section_name, "warning", "sección sin enlace")
                    continue
                href = str(anchor["href"])
                if not href.startswith("http"):
                    href = BASE_URL + href
                seccion = _normalize_seccion(section_name)
                if seccion not in self.secciones:
                    log.info("GBA %s: sección %r no configurada, se omite", fecha, section_name)
                    self._add_issue(
                        fecha,
                        seccion,
                        "info",
                        f"sección no configurada ({section_name}), omitida",
                    )
                    continue
                urls.append((href, seccion))
            return self._rename_repeated(fecha, urls)

        visibles = ", ".join(available) if available else "(ninguna)"
        if available:
            # The filter returned other dates: the site ignored q[...]. Loud,
            # because then only the recent window is reachable again.
            log.warning("GBA %s: el filtro por fecha no aplicó; visibles: %s", fecha, visibles)
            self._add_issue(fecha, None, "warning", f"filtro por fecha ignorado; visibles: {visibles}")
        else:
            log.info("GBA %s: sin edición para la fecha", fecha)
            self._add_issue(fecha, None, "info", "sin edición para la fecha")
        return []

    def _rename_repeated(
        self, fecha: date, urls: list[tuple[str, str]]
    ) -> list[tuple[str, str]]:
        """Two links with one section name would share a file and lose the second.

        Seen on 2024-04-08: two JUDICIAL links, the second being the
        jurisprudencia section mislabelled by the site.
        """
        listed = {seccion for _url, seccion in urls}
        out: list[tuple[str, str]] = []
        used: set[str] = set()
        for url, seccion in urls:
            if seccion not in used:
                used.add(seccion)
                out.append((url, seccion))
            elif seccion == "segunda" and "tercera" not in listed | used:
                used.add("tercera")
                out.append((url, "tercera"))
                self._add_issue(
                    fecha, "tercera", "warning", f"JUDICIAL repetida, tomada como jurisprudencia: {url}"
                )
            else:
                log.error("GBA %s %s: sección repetida, no se baja: %s", fecha, seccion, url)
                self._add_issue(fecha, seccion, "error", f"sección repetida, no se baja: {url}")
        return out


def _normalize_seccion(name: str) -> str:
    name = name.lower()
    if name.startswith(("suplemento", "sucesion")):
        return name.replace(" ", "_")[:20]
    if "oficial" in name:
        return "primera"
    if "judicial" in name:
        return "segunda"
    if "jurisprudencia" in name:
        return "tercera"
    if "primera" in name or "legisl" in name:
        return "primera"
    if "segunda" in name or "socied" in name:
        return "segunda"
    if "tercera" in name or "licit" in name or "contrat" in name:
        return "tercera"
    return name.replace(" ", "_")[:20]
