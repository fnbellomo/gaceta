"""
Scraper for Boletín Oficial de la República Argentina (Nación).

Sections:
  primera — Legislación y Avisos Oficiales
  segunda — Sociedades y Avisos Judiciales
  tercera — Contrataciones del Estado

Current download flow (2026):
  1) Select date in server-side session:
     GET /edicion/actualizar/DD-MM-YYYY
  2) Download each section as base64-encoded PDF:
     POST /pdf/download_section  with form field nombreSeccion

The site's own frontend (js/calendario.js, onDayClick) builds this URL as
DD-MM-YYYY, not ISO. Sending ISO silently no-ops (200, body "{}") and leaves
the session on whatever edition was already selected (falls back to today) —
verified by requesting several unrelated dates and getting byte-identical
PDFs back every time.

The endpoint returns JSON with key "pdfBase64" when the section exists for that
date. Missing/empty payload means no section on that day.
"""

from __future__ import annotations

import asyncio
import base64
import logging
import re
from datetime import date
from pathlib import Path

import httpx
import pymupdf

from gaceta.sources.nacion import BASE_URL

from .base import BaseScraper, ScrapedPdf, provincia_month_dir

_SECTION_MAP = {"primera": "1", "segunda": "2", "tercera": "3"}
log = logging.getLogger(__name__)

# The masthead prints "martes 24 de noviembre de 2026". Requiring the weekday
# avoids treating a decree date inside the body as the edition date.
_EDITION_DATE_RE = re.compile(
    r"\b(?:lunes|martes|miércoles|miercoles|jueves|viernes|sábado|sabado|domingo)"
    r"\s+(\d{1,2})\s+de\s+([a-záéíóúñ]+)\s+de\s+(\d{4})",
    re.IGNORECASE,
)
_MESES = {
    "enero": 1,
    "febrero": 2,
    "marzo": 3,
    "abril": 4,
    "mayo": 5,
    "junio": 6,
    "julio": 7,
    "agosto": 8,
    "septiembre": 9,
    "setiembre": 9,
    "octubre": 10,
    "noviembre": 11,
    "diciembre": 12,
}


def edition_date_from_text(text: str) -> date | None:
    """First masthead date in a Nación page, or None if the line is absent."""
    match = _EDITION_DATE_RE.search(text)
    if match is None:
        return None
    month = _MESES.get(match.group(2).lower())
    if month is None:
        return None
    try:
        return date(int(match.group(3)), month, int(match.group(1)))
    except ValueError:
        return None


def edition_date_in_pdf(path: Path) -> date | None:
    """Read the edition date off page 1. Raises if the file is not a PDF."""
    doc = pymupdf.open(path)  # type: ignore[no-untyped-call]
    try:
        if doc.page_count < 1:
            return None
        text = doc[0].get_text()  # type: ignore[no-untyped-call]
        return edition_date_from_text(str(text))
    finally:
        doc.close()  # type: ignore[no-untyped-call]


class NacionScraper(BaseScraper):
    provincia = "nacion"
    secciones = ["primera", "segunda", "tercera"]

    async def download_date(
        self,
        fecha: date,
        destdir: Path,
        client: httpx.AsyncClient,
    ) -> list[ScrapedPdf]:
        self._reset_issues()
        out_dir = provincia_month_dir(destdir, self.provincia, fecha)
        out_dir.mkdir(parents=True, exist_ok=True)

        try:
            # Nación keeps the selected date in the server-side session. The
            # path segment must be DD-MM-YYYY (the site's own calendario.js).
            # ISO is accepted with HTTP 200 and body "{}" — the same body a
            # successful select returns — and the session stays on today's
            # edition. The body is not a success signal; the masthead date
            # inside the PDF is.
            fecha_dmy = fecha.strftime("%d-%m-%Y")
            session_resp = await client.get(f"{BASE_URL}/edicion/actualizar/{fecha_dmy}")
            session_resp.raise_for_status()
        except httpx.HTTPError as exc:
            log.error("Nación %s: date select falló: %s", fecha, exc)
            self._add_issue(fecha, None, "error", f"date select falló: {exc}")
            return []

        results: list[ScrapedPdf] = []
        for seccion in _SECTION_MAP:
            dest = out_dir / f"{fecha.isoformat()}-{seccion}.pdf"
            if dest.exists():
                status, detail = _inspect_pdf(dest, fecha)
                if status == "ok":
                    results.append(ScrapedPdf(self.provincia, fecha, seccion, dest))
                    continue
                if status == "undated":
                    log.warning("Nación %s %s: %s", fecha, seccion, detail)
                    self._add_issue(fecha, seccion, "warning", detail)
                    results.append(ScrapedPdf(self.provincia, fecha, seccion, dest))
                    continue
                # Stale or wrong-edition cache. Drop it and download again;
                # the error is recorded only if the fresh bytes are also wrong.
                log.warning(
                    "Nación %s %s: caché inválida (%s), se vuelve a bajar",
                    fecha,
                    seccion,
                    detail,
                )
                dest.unlink()
            saved = await self._download_section(client, fecha, seccion, dest)
            if saved is not None:
                results.append(saved)
        return results

    async def _download_section(
        self,
        client: httpx.AsyncClient,
        fecha: date,
        seccion: str,
        dest: Path,
    ) -> ScrapedPdf | None:
        resp: httpx.Response | None = None
        for attempt in range(_MAX_RETRIES + 1):
            if attempt == 0:
                # Back-to-back section POSTs across a date range trip the
                # site's rate limit (HTTP 429 burst seen on 2026-12-08).
                await asyncio.sleep(_POLITE_DELAY_S)
            try:
                resp = await client.post(
                    f"{BASE_URL}/pdf/download_section",
                    data={"nombreSeccion": seccion},
                )
            except httpx.HTTPError as exc:
                log.error("Nación %s %s: descarga falló: %s", fecha, seccion, exc)
                self._add_issue(fecha, seccion, "error", f"descarga falló: {exc}")
                return None
            if resp.status_code not in (429, 503) or attempt == _MAX_RETRIES:
                break
            delay = _retry_delay(resp, attempt)
            log.warning(
                "Nación %s %s: HTTP %s, reintento %s/%s en %ss",
                fecha,
                seccion,
                resp.status_code,
                attempt + 1,
                _MAX_RETRIES,
                delay,
            )
            await asyncio.sleep(delay)
        if resp is None:
            return None

        content_type = resp.headers.get("content-type", "")
        html = "html" in content_type.lower()
        if resp.status_code >= 500 or html:
            self._reject_non_pdf(fecha, seccion, resp.status_code)
            return None

        if resp.status_code >= 400:
            log.error("Nación %s %s: HTTP %s", fecha, seccion, resp.status_code)
            self._add_issue(fecha, seccion, "error", f"HTTP {resp.status_code}")
            return None

        try:
            payload = resp.json()
        except ValueError as exc:
            log.error("Nación %s %s: JSON inválido: %s", fecha, seccion, exc)
            self._add_issue(fecha, seccion, "error", f"JSON inválido: {exc}")
            return None

        b64_pdf = payload.get("pdfBase64") if isinstance(payload, dict) else None
        if not isinstance(b64_pdf, str) or not b64_pdf:
            keys = list(payload)[:8] if isinstance(payload, dict) else type(payload).__name__
            # "{}" here is a section that does not exist, not the date-select
            # no-op (that one still returns today's pdfBase64). Log the keys
            # so an empty payload cannot pass unnoticed.
            log.warning("Nación %s %s: payload sin pdfBase64 (keys=%s)", fecha, seccion, keys)
            self._add_issue(fecha, seccion, "warning", f"payload sin pdfBase64 (keys={keys})")
            return None

        try:
            dest.write_bytes(base64.b64decode(b64_pdf))
        except (ValueError, OSError) as exc:
            log.error("Nación %s %s: no se pudo escribir el PDF: %s", fecha, seccion, exc)
            self._add_issue(fecha, seccion, "error", f"no se pudo escribir el PDF: {exc}")
            dest.unlink(missing_ok=True)
            return None

        status, detail = _inspect_pdf(dest, fecha)
        if status == "ok":
            return ScrapedPdf(self.provincia, fecha, seccion, dest)
        if status == "undated":
            log.warning("Nación %s %s: %s", fecha, seccion, detail)
            self._add_issue(fecha, seccion, "warning", detail)
            return ScrapedPdf(self.provincia, fecha, seccion, dest)
        severity, detail = _mismatch_severity(status, detail, fecha)
        getattr(log, "error" if severity == "error" else severity)(
            "Nación %s %s: %s", fecha, seccion, detail
        )
        self._add_issue(fecha, seccion, severity, detail)
        dest.unlink(missing_ok=True)
        return None

    def _reject_non_pdf(self, fecha: date, seccion: str, status: int) -> None:
        # A weekend select makes the PDF endpoint answer 500 HTML instead of
        # today's bulletin. A weekday 500 is ambiguous (holiday or the
        # endpoint is down) and stays a warning, not a silent skip.
        if status >= 500 and fecha.weekday() >= 5:
            severity, message = "info", f"sin edición (HTTP {status})"
            log.info("Nación %s %s: %s", fecha, seccion, message)
        elif status >= 500:
            severity = "warning"
            message = f"HTTP {status} en día hábil (feriado o endpoint caído)"
            log.warning("Nación %s %s: %s", fecha, seccion, message)
        else:
            severity = "error"
            message = f"respuesta HTML en lugar de JSON (HTTP {status})"
            log.error("Nación %s %s: %s", fecha, seccion, message)
        self._add_issue(fecha, seccion, severity, message)

    async def _pdf_urls(
        self, fecha: date, client: httpx.AsyncClient
    ) -> list[tuple[str, str]]:
        # Unused: Nación needs date/session selection + JSON PDF endpoint.
        return []


_MAX_RETRIES = 5
_POLITE_DELAY_S = 1.0


def _retry_delay(resp: httpx.Response, attempt: int) -> float:
    """Seconds to wait before retry ``attempt`` (0-based): Retry-After when
    the server sends one, else 5, 10, 20, 40, 60."""
    header = resp.headers.get("retry-after", "")
    if header.strip().isdigit():
        return float(min(int(header), 120))
    return float(min(5 * 2**attempt, 60))


def _mismatch_severity(status: str, detail: str, fecha: date) -> tuple[str, str]:
    """Severity for a downloaded PDF that is not the requested edition.

    The date-select bug served *today's* edition for any past date: found is
    later than requested, an error. For a date with no edition (weekend,
    holiday) the site now serves the previous edition: found is earlier. That
    is "sin edición", not a failure: info on weekends, warning on weekdays.
    """
    if status != "mismatch":
        return "error", detail
    match = re.search(r"edición (\d{4}-\d{2}-\d{2})", detail)
    found = date.fromisoformat(match.group(1)) if match else None
    if found is None or found > fecha:
        return "error", detail
    if fecha.weekday() >= 5:
        return "info", f"sin edición (el sitio sirve la anterior: {detail})"
    return "warning", f"sin edición en día hábil, ¿feriado? ({detail})"


def _inspect_pdf(dest: Path, fecha: date) -> tuple[str, str]:
    """Classify a downloaded Nación PDF against the date that was requested.

    Returns ``(status, detail)`` with status ``ok``, ``undated``, ``mismatch``
    or ``bad``. Does not log or delete: callers decide whether a bad cache is
    worth one more download.
    """
    with dest.open("rb") as fh:
        if fh.read(5) != b"%PDF-":
            return "bad", "el archivo no es un PDF"
    try:
        found = edition_date_in_pdf(dest)
    except Exception as exc:
        return "bad", f"no se pudo abrir el PDF: {exc}"
    if found is None:
        return "undated", "fecha de edición no encontrada en el PDF"
    if found != fecha:
        return (
            "mismatch",
            f"PDF es la edición {found.isoformat()}, no {fecha.isoformat()}",
        )
    return "ok", ""
