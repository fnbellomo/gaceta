"""Post-split quality check.

One place for the per-province/section bands. The orchestrator records one
row per edición/sección (and one event per download/parse failure), logs
WARN/ERROR with provincia/fecha/sección, and writes a JSON report under
``data/quality/``. ``--strict`` exits non-zero when a configured section
that has pages yields 0 items, about a page of text ends up in no item, a PDF
is byte-identical to another date, or a download/parse failed. Zero pages, and a section marked ``allow_absent``,
are warnings.

Item-count bands start from ``docs/calibration-status.md`` and were widened
with the 2026-11-24..30 verification run. A count outside the band is a
WARN. It is not, by itself, a strict failure: daily volume moves, and the
``% sin final_line`` is not a bug signal for normative acts.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any

from gaceta.parser.schemas import Item
from gaceta.pipeline.coverage import Coverage
from gaceta.scrapers.base import ScrapeIssue

log = logging.getLogger("pipeline.quality")

SHORT_BODY_CHARS = 80
LONG_ENTITY_CHARS = 240
# A long PDF with under a quarter of the minimum items is a wrong profile, not
# a quiet day: Nación segunda 2018 gave 15 items out of 297 as a mere warning.
COLLAPSE_RATIO = 0.25
COLLAPSE_MIN_PAGES = 20
# Text of the PDF in no item: any run is a warning, about a page is an error.
LOST_CHARS_ERROR = 3000


# GBA judicial closes with ~10 pages of court duty rosters ("Nº 3: 1ra. de
# marzo, 2da. de julio."): headings, and lines that name two or more months.
_MONTH = (
    r"(?:enero|febrero|marzo|abril|mayo|junio|julio|agosto|sep?tiembre|octubre|noviembre"
    r"|diciembre)"
)
_GBA_DUTY_ROSTER = re.compile(
    rf"^\s*(?:N[º°]\s*\d+\s*:|PRIMERA:|SEGUNDA:|TERCERA:|SALA\s|Fuero\s|Juzgados?\s|C[áa]maras?\s"
    rf"|Tribunal(?:es)?\s(?:en lo|del|de)\s|DEPARTAMENTO JUDICIAL|Con sede)|{_MONTH}.*\b{_MONTH}",
    re.IGNORECASE,
)


# GBA judicial: "Nómina de Diarios Inscriptos", newspapers per court district.
_GBA_NEWSPAPERS = re.compile(
    r"scba\.gov\.ar/informacion/diarios|(?:Para el Departamento Judicial de[\s\S]*){2}"
)


@dataclass(frozen=True)
class SectionThreshold:
    """Expected band for one (provincia, sección).

    ``optional`` means 0 items is not an error (CABA trimestrales: the
    section is often absent). A downloaded, non-optional section with 0
    items, or with a collapsed count (COLLAPSE_RATIO), is a hard failure.
    """

    min_items: int
    max_items: int | None = None
    max_pct_short_body: float = 20.0
    max_pct_no_entity: float = 50.0
    max_pct_long_entity: float = 10.0
    optional: bool = False
    # The edition sometimes ships without this section (GBA jurisprudencia).
    # Absence is a warning, not a strict failure. A downloaded PDF that then
    # splits to 0 items is still an error.
    allow_absent: bool = False
    # Published only on some days or years (GBA suplementos): absence is normal
    # and leaves no event.
    extra: bool = False
    # Lines that belong to no notice, so losing them is right (see coverage.py).
    not_a_notice: re.Pattern[str] | None = None
    page_without_notices: re.Pattern[str] | None = None


# min/max items: calibration anchor, then the 2026-11-24..30 observed range.
# The band is wider than either source so a normal quiet day does not WARN;
# 0 items on a non-optional section that actually has pages still ERRORs.
THRESHOLDS: dict[tuple[str, str], SectionThreshold] = {
    # calibration 36–60. Observed 2026-11-24..30: 62–80.
    ("nacion", "primera"): SectionThreshold(
        min_items=30, max_items=140, max_pct_short_body=15, max_pct_no_entity=40
    ),
    # calibration 199–307. Observed 262–390.
    ("nacion", "segunda"): SectionThreshold(
        min_items=150, max_items=550, max_pct_short_body=15, max_pct_no_entity=25
    ),
    # calibration 30–118. Observed 65–98 (88 is 2026-11-27 after the teal H4).
    ("nacion", "tercera"): SectionThreshold(
        min_items=30, max_items=220, max_pct_short_body=20, max_pct_no_entity=30
    ),
    # calibration 167–227. Observed 141–301 (141 is a short edition, 86 pages).
    ("gba", "primera"): SectionThreshold(
        min_items=100, max_items=450, max_pct_short_body=15, max_pct_no_entity=40
    ),
    # calibration 443. Observed 302–570.
    ("gba", "segunda"): SectionThreshold(
        min_items=200,
        max_items=800,
        max_pct_short_body=15,
        max_pct_no_entity=40,
        not_a_notice=_GBA_DUTY_ROSTER,
        page_without_notices=_GBA_NEWSPAPERS,
    ),
    # calibration 2. Observed 4 when the section is published.
    # Jurisprudencia is absent from the listing on some days (2026-11-24/25).
    ("gba", "tercera"): SectionThreshold(
        min_items=1,
        max_items=20,
        max_pct_short_body=30,
        max_pct_no_entity=60,
        allow_absent=True,
    ),
    # 2014-2018, one row per causante (~70 chars). Observed 282–706.
    ("gba", "sucesion"): SectionThreshold(
        min_items=150, max_items=1000, max_pct_short_body=100, extra=True
    ),
    ("gba", "suplemento"): SectionThreshold(min_items=1, extra=True),
    ("gba", "suplemento_1"): SectionThreshold(min_items=1, extra=True),
    ("gba", "suplemento_2"): SectionThreshold(min_items=1, extra=True),
    # calibration 263. Observed 197–308.
    ("caba", "decretos"): SectionThreshold(
        min_items=120, max_items=500, max_pct_short_body=20, max_pct_no_entity=40
    ),
    # 0 pages detected ⇒ 0 items, and some days match nothing. Not an error.
    ("caba", "trimestrales"): SectionThreshold(
        min_items=0,
        max_items=10,
        max_pct_short_body=50,
        max_pct_no_entity=80,
        optional=True,
    ),
    # calibration 81 (one fat edition). Observed this week 29–35.
    ("caba", "comunicados"): SectionThreshold(
        min_items=15, max_items=150, max_pct_short_body=25, max_pct_no_entity=70
    ),
    # calibration 51. Observed 52–66.
    ("caba", "licitaciones"): SectionThreshold(
        min_items=25, max_items=150, max_pct_short_body=25, max_pct_no_entity=70
    ),
    # calibration 68. Observed 27–51.
    ("caba", "notificaciones"): SectionThreshold(
        min_items=15, max_items=150, max_pct_short_body=25, max_pct_no_entity=70
    ),
    # calibration 6. Observed 2 when the section is in the PDF; other days 0 pages.
    ("caba", "edictos"): SectionThreshold(
        min_items=1, max_items=40, max_pct_short_body=30, max_pct_no_entity=70
    ),
    # calibration 10, status 🟡. Observed 3–29.
    ("cordoba", "legislacion"): SectionThreshold(
        min_items=1, max_items=50, max_pct_short_body=25, max_pct_no_entity=50
    ),
    # calibration 221. Observed 232–312.
    ("cordoba", "judiciales"): SectionThreshold(
        min_items=150, max_items=450, max_pct_short_body=20, max_pct_no_entity=50
    ),
    # calibration 114. Observed 130–165.
    ("cordoba", "sociedades"): SectionThreshold(
        min_items=80, max_items=250, max_pct_short_body=15, max_pct_no_entity=30
    ),
    # calibration 46. Observed 86–100.
    ("cordoba", "licitaciones"): SectionThreshold(
        min_items=30, max_items=180, max_pct_short_body=25, max_pct_no_entity=40
    ),
    # calibration 15. Observed 1–15.
    ("cordoba", "municipalidades"): SectionThreshold(
        min_items=1, max_items=40, max_pct_short_body=25, max_pct_no_entity=50, allow_absent=True
    ),
    # calibration 20, page_range fixed at the first 10 pages
    ("neuquen", "completo"): SectionThreshold(
        min_items=5, max_items=80, max_pct_short_body=25, max_pct_no_entity=40
    ),
}


def threshold_for(provincia: str, seccion: str) -> SectionThreshold:
    """Band for a section. Unknown sections still reject 0 items."""
    return THRESHOLDS.get((provincia, seccion), SectionThreshold(min_items=1))


@dataclass
class ItemMetrics:
    n_items: int
    n_empty_body: int
    pct_short_body: float
    pct_no_entity: float
    pct_final_line: float
    n_long_entity: int
    long_entity_samples: list[str] = field(default_factory=list)


def measure_items(items: list[Item]) -> ItemMetrics:
    """Percentages are 0 when there are no items (the 0-items signal is separate)."""
    n = len(items)
    if n == 0:
        return ItemMetrics(0, 0, 0.0, 0.0, 0.0, 0, [])
    empty = 0
    short = 0
    no_entity = 0
    with_final = 0
    long_samples: list[str] = []
    n_long = 0
    for item in items:
        body = item.body.strip()
        if not body:
            empty += 1
        if len(body) < SHORT_BODY_CHARS:
            short += 1
        if not item.entity.strip():
            no_entity += 1
        if item.final_line.strip():
            with_final += 1
        entity = item.entity.strip()
        if len(entity) >= LONG_ENTITY_CHARS:
            n_long += 1
            if len(long_samples) < 3:
                long_samples.append(entity[:160])
    return ItemMetrics(
        n_items=n,
        n_empty_body=empty,
        pct_short_body=100.0 * short / n,
        pct_no_entity=100.0 * no_entity / n,
        pct_final_line=100.0 * with_final / n,
        n_long_entity=n_long,
        long_entity_samples=long_samples,
    )


@dataclass
class SectionFinding:
    provincia: str
    fecha: date
    seccion: str
    n_items: int
    n_pages: int
    items_per_page: float | None
    pct_short_body: float
    pct_no_entity: float
    pct_final_line: float
    n_empty_body: int
    n_long_entity: int
    pdf_sha256: str | None
    pdf_path: str | None
    duplicate_of: date | None
    level: str
    messages: list[str]


@dataclass
class QualityEvent:
    provincia: str
    fecha: date
    seccion: str | None
    level: str
    kind: str
    message: str


def _emit(level: str, provincia: str, fecha: date, seccion: str | None, message: str) -> None:
    line = "quality %s %s %s: %s"
    args = (provincia, fecha.isoformat(), seccion or "-", message)
    if level == "error":
        log.error(line, *args)
    elif level == "warning":
        log.warning(line, *args)
    else:
        log.info(line, *args)


class QualityRun:
    """Accumulator for one pipeline invocation."""

    def __init__(self, provincias: list[str], desde: date, hasta: date) -> None:
        self.provincias = list(provincias)
        self.desde = desde
        self.hasta = hasta
        self.run_id = datetime.now().strftime("%Y%m%dT%H%M%S")
        self.sections: list[SectionFinding] = []
        self.events: list[QualityEvent] = []
        self._first_by_hash: dict[tuple[str, str, str], SectionFinding] = {}
        self._hash_cache: dict[str, str] = {}

    def hash_for(self, path: Path) -> str | None:
        key = str(path.resolve())
        cached = self._hash_cache.get(key)
        if cached is not None:
            return cached
        if not path.is_file():
            return None
        digest = hashlib.sha256()
        with path.open("rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                digest.update(chunk)
        value = digest.hexdigest()
        self._hash_cache[key] = value
        return value

    def add_section(
        self,
        *,
        provincia: str,
        fecha: date,
        seccion: str,
        items: list[Item],
        n_pages: int,
        pdf_sha256: str | None,
        pdf_path: str | None,
        coverage: Coverage | None = None,
    ) -> SectionFinding:
        metrics = measure_items(items)
        threshold = threshold_for(provincia, seccion)
        level = "ok"
        messages: list[str] = []
        rank = {"ok": 0, "info": 1, "warning": 2, "error": 3}

        def bump(new_level: str, message: str) -> None:
            nonlocal level
            if rank[new_level] > rank[level]:
                level = new_level
            messages.append(message)

        if metrics.n_items == 0 and threshold.optional:
            bump("info", "sección opcional con 0 ítems")
        elif metrics.n_items == 0 and n_pages == 0:
            # The edition simply does not carry this section (CABA edictos
            # on a day with no "Edictos Particulares"). Not a split failure.
            bump("warning", "sección no publicada en esta edición (0 páginas)")
        elif metrics.n_items == 0:
            bump("error", "sección configurada con 0 ítems")
        else:
            if (
                metrics.n_items < COLLAPSE_RATIO * threshold.min_items
                and n_pages >= COLLAPSE_MIN_PAGES
            ):
                bump(
                    "error",
                    f"{metrics.n_items} ítems en {n_pages} páginas (mínimo "
                    f"{threshold.min_items}): el perfil no corresponde al diseño",
                )
            elif metrics.n_items < threshold.min_items:
                bump(
                    "warning",
                    f"ítems {metrics.n_items} bajo el mínimo {threshold.min_items}",
                )
            if threshold.max_items is not None and metrics.n_items > threshold.max_items:
                bump(
                    "warning",
                    f"ítems {metrics.n_items} sobre el máximo {threshold.max_items}",
                )
        if metrics.n_items and metrics.pct_short_body > threshold.max_pct_short_body:
            bump(
                "warning",
                f"body corto (<{SHORT_BODY_CHARS}) {metrics.pct_short_body:.0f}% "
                f"(máx {threshold.max_pct_short_body:.0f}%; vacíos {metrics.n_empty_body})",
            )
        if metrics.n_items and metrics.pct_no_entity > threshold.max_pct_no_entity:
            bump(
                "warning",
                f"sin entity {metrics.pct_no_entity:.0f}% (máx {threshold.max_pct_no_entity:.0f}%)",
            )
        if metrics.n_items:
            pct_long = 100.0 * metrics.n_long_entity / metrics.n_items
            if pct_long > threshold.max_pct_long_entity and metrics.n_long_entity >= 3:
                sample = metrics.long_entity_samples[0] if metrics.long_entity_samples else ""
                bump(
                    "warning",
                    f"entidades largas (≥{LONG_ENTITY_CHARS}) {metrics.n_long_entity} "
                    f"({pct_long:.0f}%); ej. {sample}",
                )

        if coverage is not None and coverage.lost_runs and metrics.n_items:
            worst = max(coverage.lost_runs, key=lambda run: run.chars)
            bump(
                "error" if coverage.lost_chars >= LOST_CHARS_ERROR else "warning",
                f"{coverage.lost_chars} caracteres del PDF ({coverage.pct_lost:.1f}%) fuera de "
                f"todo ítem; el tramo mayor en pág. {worst.page + 1}: {worst.sample!r}",
            )
        per_page = None if n_pages <= 0 else round(metrics.n_items / n_pages, 3)
        finding = SectionFinding(
            provincia=provincia,
            fecha=fecha,
            seccion=seccion,
            n_items=metrics.n_items,
            n_pages=n_pages,
            items_per_page=per_page,
            pct_short_body=round(metrics.pct_short_body, 1),
            pct_no_entity=round(metrics.pct_no_entity, 1),
            pct_final_line=round(metrics.pct_final_line, 1),
            n_empty_body=metrics.n_empty_body,
            n_long_entity=metrics.n_long_entity,
            pdf_sha256=pdf_sha256,
            pdf_path=pdf_path,
            duplicate_of=None,
            level=level,
            messages=messages,
        )
        self.sections.append(finding)
        self._note_hash(finding)
        summary = (
            f"items={finding.n_items} pages={finding.n_pages} "
            f"items/pág={finding.items_per_page} "
            f"body_corto={finding.pct_short_body:.0f}% "
            f"sin_entity={finding.pct_no_entity:.0f}% "
            f"final_line={finding.pct_final_line:.0f}%"
        )
        if finding.messages:
            summary = summary + " | " + "; ".join(finding.messages)
        _emit(finding.level if finding.level != "ok" else "info", provincia, fecha, seccion, summary)
        return finding

    def _note_hash(self, finding: SectionFinding) -> None:
        if not finding.pdf_sha256:
            return
        key = (finding.provincia, finding.seccion, finding.pdf_sha256)
        previous = self._first_by_hash.get(key)
        if previous is None:
            self._first_by_hash[key] = finding
            return
        if previous.fecha == finding.fecha:
            return
        self._mark_duplicate(finding, previous.fecha)
        self._mark_duplicate(previous, finding.fecha)

    def _mark_duplicate(self, finding: SectionFinding, other: date) -> None:
        if finding.duplicate_of is not None:
            return
        finding.duplicate_of = other
        finding.level = "error"
        short = (finding.pdf_sha256 or "")[:12]
        message = f"PDF duplicado de {other.isoformat()} (sha256 {short})"
        finding.messages.append(message)
        _emit("error", finding.provincia, finding.fecha, finding.seccion, message)

    def add_event(
        self,
        provincia: str,
        fecha: date,
        seccion: str | None,
        level: str,
        kind: str,
        message: str,
    ) -> QualityEvent:
        event = QualityEvent(provincia, fecha, seccion, level, kind, message)
        self.events.append(event)
        _emit(level, provincia, fecha, seccion, f"{kind}: {message}")
        return event

    def add_scrape_issue(self, issue: ScrapeIssue) -> None:
        self.add_event(
            issue.provincia,
            issue.fecha,
            issue.seccion,
            issue.severity if issue.severity in ("info", "warning", "error") else "warning",
            "download",
            issue.message,
        )

    def note_day_without_pdfs(self, provincia: str, fecha: date, issues: list[ScrapeIssue]) -> None:
        """A day that produced no PDF. Silent empties become a warning.

        If the scraper already explained the gap (holiday, 404, listing
        window), that event is enough. A completely silent ``[]`` is the
        failure mode this check exists to catch.
        """
        if issues:
            return
        weekend = fecha.weekday() >= 5
        self.add_event(
            provincia,
            fecha,
            None,
            "info" if weekend else "warning",
            "no_edition",
            "sin PDF (fin de semana)" if weekend else "sin PDF en día hábil, sin error del scraper",
        )

    def note_missing_sections(
        self,
        provincia: str,
        fecha: date,
        present: set[str],
        configured: list[str],
    ) -> None:
        """Configured section missing from a day that otherwise downloaded."""
        if not present:
            return
        for seccion in configured:
            if seccion in present:
                continue
            threshold = threshold_for(provincia, seccion)
            if threshold.extra:
                continue
            if threshold.optional:
                level, message = "info", "sección opcional ausente"
            elif threshold.allow_absent:
                level, message = "warning", "sección no publicada en esta edición"
            else:
                level, message = "error", "sección configurada ausente en la edición"
            self.add_event(provincia, fecha, seccion, level, "section_absent", message)

    def hard_failures(self) -> list[str]:
        """0 items, duplicate editions, absent sections, download/parse errors."""
        found: list[str] = []
        for section in self.sections:
            if section.level != "error":
                continue
            detail = "; ".join(section.messages) or "error"
            found.append(
                f"{section.provincia} {section.fecha.isoformat()} {section.seccion}: {detail}"
            )
        for event in self.events:
            if event.level != "error":
                continue
            seccion = event.seccion or "-"
            found.append(
                f"{event.provincia} {event.fecha.isoformat()} {seccion}: {event.kind}: {event.message}"
            )
        return found

    def to_dict(self) -> dict[str, Any]:
        def section_row(row: SectionFinding) -> dict[str, Any]:
            return {
                "provincia": row.provincia,
                "fecha": row.fecha.isoformat(),
                "seccion": row.seccion,
                "n_items": row.n_items,
                "n_pages": row.n_pages,
                "items_per_page": row.items_per_page,
                "pct_short_body": row.pct_short_body,
                "pct_no_entity": row.pct_no_entity,
                "pct_final_line": row.pct_final_line,
                "n_empty_body": row.n_empty_body,
                "n_long_entity": row.n_long_entity,
                "pdf_sha256": row.pdf_sha256,
                "pdf_path": row.pdf_path,
                "duplicate_of": row.duplicate_of.isoformat() if row.duplicate_of else None,
                "level": row.level,
                "messages": row.messages,
            }

        def event_row(row: QualityEvent) -> dict[str, Any]:
            return {
                "provincia": row.provincia,
                "fecha": row.fecha.isoformat(),
                "seccion": row.seccion,
                "level": row.level,
                "kind": row.kind,
                "message": row.message,
            }

        return {
            "run_id": self.run_id,
            "provincias": self.provincias,
            "desde": self.desde.isoformat(),
            "hasta": self.hasta.isoformat(),
            "hard_failures": self.hard_failures(),
            "sections": [section_row(row) for row in self.sections],
            "events": [event_row(row) for row in self.events],
        }

    def write_json(self, directory: Path) -> Path:
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f"{self.run_id}.json"
        path.write_text(
            json.dumps(self.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        log.info(
            "quality report %s sections=%d events=%d hard_failures=%d",
            path,
            len(self.sections),
            len(self.events),
            len(self.hard_failures()),
        )
        return path

    def store_rows(self) -> list[dict[str, Any]]:
        """Flat rows for the DuckDB ``quality`` table."""
        rows: list[dict[str, Any]] = []
        for section in self.sections:
            rows.append(
                {
                    "kind": "section",
                    "provincia": section.provincia,
                    "fecha": section.fecha,
                    "seccion": section.seccion,
                    "level": section.level,
                    "n_items": section.n_items,
                    "n_pages": section.n_pages,
                    "items_per_page": section.items_per_page,
                    "pct_short_body": section.pct_short_body,
                    "pct_no_entity": section.pct_no_entity,
                    "pct_final_line": section.pct_final_line,
                    "n_long_entity": section.n_long_entity,
                    "pdf_sha256": section.pdf_sha256,
                    "duplicate_of": section.duplicate_of,
                    "message": "; ".join(section.messages),
                }
            )
        for event in self.events:
            rows.append(
                {
                    "kind": "event",
                    "provincia": event.provincia,
                    "fecha": event.fecha,
                    "seccion": event.seccion,
                    "level": event.level,
                    "n_items": None,
                    "n_pages": None,
                    "items_per_page": None,
                    "pct_short_body": None,
                    "pct_no_entity": None,
                    "pct_final_line": None,
                    "n_long_entity": None,
                    "pdf_sha256": None,
                    "duplicate_of": None,
                    "message": f"{event.kind}: {event.message}",
                }
            )
        return rows
