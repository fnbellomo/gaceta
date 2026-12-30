"""
Scraper for Boletín Oficial del Gobierno de la Ciudad Autónoma de Buenos Aires (CABA).

CABA publishes a single unified PDF per day (all sections in one file):
  https://documentosboletinoficial.buenosaires.gob.ar/publico/YYYYMMDD.pdf

The physical PDF is one file, but it contains 6 logical sub-documents by page
range (decretos / trimestrales / comunicados / licitaciones / notificaciones /
edictos). We emit one ScrapedPdf per logical seccion pointing at the same
on-disk path (BaseScraper.download_date deduplicates by URL).

Publication days: Monday–Friday (no weekend editions). A 404 means no edition.
"""

from __future__ import annotations

import logging
from datetime import date

import httpx

from gaceta.sources.caba import BASE_URL

from .base import BaseScraper

log = logging.getLogger(__name__)


class CabaScraper(BaseScraper):
    provincia = "caba"
    secciones = [
        "decretos",
        "trimestrales",
        "comunicados",
        "licitaciones",
        "notificaciones",
        "edictos",
    ]

    async def _pdf_urls(
        self, fecha: date, client: httpx.AsyncClient
    ) -> list[tuple[str, str]]:
        date_str = fecha.strftime("%Y%m%d")
        url = f"{BASE_URL}/{date_str}.pdf"
        try:
            # Do not follow redirects. A missing day answers 302 to
            # /noexiste.html, and following it yields HTTP 200 HTML that the
            # downloader would save as if it were the bulletin.
            resp = await client.head(url, follow_redirects=False)
        except httpx.HTTPError as exc:
            log.error("CABA %s: HEAD falló: %s", fecha, exc)
            self._add_issue(fecha, None, "error", f"HEAD falló: {exc}")
            return []
        if resp.status_code == 200:
            content_type = resp.headers.get("content-type", "")
            if "html" in content_type.lower():
                log.error("CABA %s: HEAD 200 pero Content-Type %s", fecha, content_type)
                self._add_issue(fecha, None, "error", f"HEAD 200 con Content-Type {content_type}")
                return []
            return [(url, seccion) for seccion in self.secciones]
        if resp.status_code in (301, 302, 303, 307, 308, 404):
            location = resp.headers.get("location", "")
            log.info("CABA %s: sin edición (HTTP %s %s)", fecha, resp.status_code, location)
            self._add_issue(
                fecha,
                None,
                "info",
                f"sin edición (HTTP {resp.status_code} {location})".strip(),
            )
            return []
        log.error("CABA %s: HEAD HTTP %s", fecha, resp.status_code)
        self._add_issue(fecha, None, "error", f"HEAD HTTP {resp.status_code}")
        return []
