"""
Scraper for Boletín Oficial de la Provincia de Neuquén.

The listing page at https://boficial.neuquen.gov.ar/Boletines exposes recent
bulletins as cards with:
  - publication date (DD/MM/YYYY)
  - "Detalle" link
  - "Descargar" link to /Boletines/boletin_<numero>.pdf

The site currently presents an invalid TLS certificate chain for some clients,
so requests are performed with verify=False for this source only.
"""

from __future__ import annotations

import logging
import re
from datetime import date
from pathlib import Path

import httpx
from bs4 import BeautifulSoup
from bs4.element import Tag

from gaceta.sources.neuquen import BASE_URL, LIST_URL

from .base import BaseScraper, ScrapedPdf, _download_file, provincia_month_dir

log = logging.getLogger(__name__)

# Date formats seen on the site: "02/09/2025" or "2 de septiembre de 2025"
_DATE_RE = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{4})")


class NeuquenScraper(BaseScraper):
    provincia = "neuquen"
    secciones = ["completo"]

    async def download_date(
        self,
        fecha: date,
        destdir: Path,
        client: httpx.AsyncClient,
    ) -> list[ScrapedPdf]:
        self._reset_issues()
        urls = await self._pdf_urls(fecha, client)
        out_dir = provincia_month_dir(destdir, self.provincia, fecha)
        out_dir.mkdir(parents=True, exist_ok=True)

        results: list[ScrapedPdf] = []
        async with httpx.AsyncClient(
            timeout=60,
            follow_redirects=True,
            verify=False,
            headers=client.headers,
        ) as insecure_client:
            for url, seccion in urls:
                dest = out_dir / f"{fecha.isoformat()}-{seccion}.pdf"
                if dest.exists():
                    results.append(ScrapedPdf(self.provincia, fecha, seccion, dest))
                    continue
                try:
                    await _download_file(insecure_client, url, dest)
                except (httpx.HTTPError, OSError) as exc:
                    log.error("Neuquén %s %s: descarga falló: %s", fecha, seccion, exc)
                    self._add_issue(fecha, seccion, "error", f"descarga falló: {exc}")
                    if dest.exists():
                        dest.unlink()
                    continue
                results.append(ScrapedPdf(self.provincia, fecha, seccion, dest))
        return results

    async def _pdf_urls(
        self, fecha: date, client: httpx.AsyncClient
    ) -> list[tuple[str, str]]:
        async with httpx.AsyncClient(
            timeout=60,
            follow_redirects=True,
            verify=False,
            headers=client.headers,
        ) as insecure_client:
            try:
                resp = await insecure_client.get(LIST_URL, follow_redirects=True)
                resp.raise_for_status()
            except httpx.HTTPError as exc:
                log.error("Neuquén %s: listado falló: %s", fecha, exc)
                self._add_issue(fecha, None, "error", f"listado falló: {exc}")
                return []

            pdf_href = _find_pdf_href(resp.text, fecha)
            if pdf_href is None:
                log.info("Neuquén %s: fecha fuera del listado", fecha)
                self._add_issue(fecha, None, "info", "fecha fuera del listado")
                return []

            if pdf_href.startswith("http"):
                pdf_url = pdf_href
            else:
                pdf_url = f"{BASE_URL}{pdf_href}"

            try:
                head = await insecure_client.head(pdf_url, follow_redirects=True)
            except httpx.HTTPError as exc:
                log.error("Neuquén %s: HEAD del PDF falló: %s", fecha, exc)
                self._add_issue(fecha, "completo", "error", f"HEAD falló: {exc}")
                return []
            if head.status_code == 200:
                return [(pdf_url, "completo")]
            log.warning("Neuquén %s: HEAD HTTP %s", fecha, head.status_code)
            self._add_issue(fecha, "completo", "warning", f"HEAD HTTP {head.status_code}")
        return []


def _find_pdf_href(html: str, fecha: date) -> str | None:
    """Parse Neuquén boletines cards and return matching PDF href for a date."""
    soup = BeautifulSoup(html, "html.parser")

    for detail_anchor in soup.find_all("a", href=re.compile(r"BoletinDetalle\?Id=\d+", re.I)):
        if not isinstance(detail_anchor, Tag):
            continue
        container: Tag = detail_anchor
        for _ in range(4):
            parent = container.parent
            if not isinstance(parent, Tag):
                break
            container = parent
        text = container.get_text(" ", strip=True)
        m = _DATE_RE.search(text)
        if not m:
            continue
        try:
            row_date = date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        except ValueError:
            continue
        if row_date != fecha:
            continue

        pdf_anchor = container.find("a", href=re.compile(r"boletin_\d+\.pdf", re.I))
        if pdf_anchor:
            return str(pdf_anchor["href"])

    return None
