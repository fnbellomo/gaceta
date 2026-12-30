"""Base scraper class for async httpx-based PDF downloads."""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import httpx

log = logging.getLogger(__name__)


@dataclass
class ScrapedPdf:
    provincia: str
    fecha: date
    seccion: str  # "primera" | "segunda" | "tercera"
    pdf_path: Path


@dataclass(frozen=True)
class ScrapeIssue:
    """A download outcome that must not disappear into an empty list.

    `severity` is "info" (no edition, outside the listing window), "warning"
    (ambiguous: holiday or a sick endpoint) or "error" (the fetch failed, or
    the bytes are not the edition that was requested).
    """

    provincia: str
    fecha: date
    seccion: str | None
    severity: str
    message: str


def provincia_month_dir(destdir: Path, provincia: str, fecha: date) -> Path:
    """
    `destdir / provincia / YYYY / MM` — never assumed to exist; callers create
    it on demand (`mkdir(parents=True, exist_ok=True)`).

    Partitioned by month because a flat `destdir / provincia` directory would
    hold ~20 years x ~300 days x up to 6 sections = tens of thousands of files
    per province, which is unusable for `ls`/glob and slow for git.
    """
    return destdir / provincia / f"{fecha.year:04d}" / f"{fecha.month:02d}"


def dated_pdf_path(data_root: Path, provincia: str, filename: str) -> Path:
    """Resolve `{provincia}/{filename}` under the year/month it lives in.

    `filename` must start with an ISO date (every scraped PDF does — see
    `provincia_month_dir`). Convenience for callers (tests, eval corpora)
    that only know the province and filename, not the full nested path.
    """
    fecha = date.fromisoformat(filename[:10])
    return provincia_month_dir(data_root, provincia, fecha) / filename


def _is_pdf(path: Path) -> bool:
    try:
        with path.open("rb") as fh:
            return fh.read(5) == b"%PDF-"
    except OSError:
        return False


class BaseScraper(ABC):
    """
    Abstract base for province scrapers.

    Subclasses implement `_pdf_urls(fecha)` returning a list of
    (url, seccion) pairs. `download_date` fetches them all and writes
    PDFs under `provincia_month_dir(destdir, provincia, fecha) / YYYY-MM-DD-{seccion}.pdf`.

    Failures are appended to `self.issues` (reset on every `download_date`)
    and logged with provincia/fecha/sección. An empty return without an issue
    is reserved for "nothing to do"; scrapers should record why.
    """

    provincia: str
    secciones: list[str]

    def __init__(self) -> None:
        self.issues: list[ScrapeIssue] = []

    def _reset_issues(self) -> None:
        self.issues = []

    def _add_issue(
        self,
        fecha: date,
        seccion: str | None,
        severity: str,
        message: str,
    ) -> None:
        self.issues.append(ScrapeIssue(self.provincia, fecha, seccion, severity, message))

    async def download_date(
        self,
        fecha: date,
        destdir: Path,
        client: httpx.AsyncClient,
    ) -> list[ScrapedPdf]:
        """Download all sections for a single date. Returns list of ScrapedPdf."""
        self._reset_issues()
        urls = await self._pdf_urls(fecha, client)
        out_dir = provincia_month_dir(destdir, self.provincia, fecha)
        out_dir.mkdir(parents=True, exist_ok=True)

        dest_by_url: dict[str, Path] = {}
        results: list[ScrapedPdf] = []
        for url, seccion in urls:
            if url not in dest_by_url:
                # First seccion seen for this URL names the on-disk file;
                # later secciones sharing the same URL reuse that path
                # (CABA: 6 logical sections, one physical PDF).
                dest_by_url[url] = out_dir / f"{fecha.isoformat()}-{seccion}.pdf"
            dest = dest_by_url[url]
            if dest.exists() and not _is_pdf(dest):
                log.error(
                    "%s %s %s: archivo en caché no es PDF, se descarta (%s)",
                    self.provincia,
                    fecha,
                    seccion,
                    dest,
                )
                dest.unlink()
            if not dest.exists():
                try:
                    await _download_file(client, url, dest)
                except (httpx.HTTPError, OSError) as exc:
                    log.error(
                        "%s %s %s: descarga falló: %s",
                        self.provincia,
                        fecha,
                        seccion,
                        exc,
                    )
                    self._add_issue(fecha, seccion, "error", f"descarga falló: {exc}")
                    if dest.exists():
                        dest.unlink()
                    continue
            if not _is_pdf(dest):
                log.error(
                    "%s %s %s: la respuesta no es un PDF (%s)",
                    self.provincia,
                    fecha,
                    seccion,
                    url,
                )
                self._add_issue(fecha, seccion, "error", "la respuesta no es un PDF")
                dest.unlink(missing_ok=True)
                continue
            results.append(ScrapedPdf(self.provincia, fecha, seccion, dest))
        return results

    @abstractmethod
    async def _pdf_urls(
        self, fecha: date, client: httpx.AsyncClient
    ) -> list[tuple[str, str]]:
        """Return [(url, seccion), ...] for the given date."""
        ...


async def _download_file(client: httpx.AsyncClient, url: str, dest: Path) -> None:
    async with client.stream("GET", url, follow_redirects=True) as response:
        response.raise_for_status()
        with dest.open("wb") as fh:
            async for chunk in response.aiter_bytes(chunk_size=65536):
                fh.write(chunk)
