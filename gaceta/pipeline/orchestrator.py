"""
Boletin Grafo pipeline orchestrator.

Downloads PDFs, parses them with GacetaParser, extracts structured data with
gaceta.extraction (rules classify each item, one PydanticAI agent per item type)
and stores everything in a DuckDB database.
"""

from __future__ import annotations

import asyncio
import logging
import os
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import httpx
import pymupdf

from gaceta.extraction import (
    ExtractionInput,
    ExtractionOutcome,
    ExtractionSettings,
    JobStore,
    classify,
    collect_batch,
    extract_live,
    submit_batch,
)
from gaceta.extraction.dedup import content_key
from gaceta.parser import GacetaParser
from gaceta.parser.profile import StyleProfile
from gaceta.parser.schemas import Item
from gaceta.pipeline.coverage import Coverage, measure_coverage
from gaceta.pipeline.quality import QualityRun, threshold_for
from gaceta.pipeline.store import Store
from gaceta.scrapers.base import ScrapedPdf, provincia_month_dir
from gaceta.sources.config import SectionConfig
from gaceta.sources.registry import all_sources, get_section, style_profiles

log = logging.getLogger("pipeline")


def _resolve_pages(pdf: ScrapedPdf, section: SectionConfig | None) -> list[int] | None:
    if section and section.page_range_detector:
        return list(section.page_range_detector(pdf.pdf_path))
    if section and section.page_range:
        return list(section.page_range)
    return None


def _pdf_page_count(path: Path) -> int:
    doc = pymupdf.open(path)  # type: ignore[no-untyped-call]
    try:
        return int(doc.page_count)
    finally:
        doc.close()  # type: ignore[no-untyped-call]


def _profile_for(
    pdf: ScrapedPdf, profiles: dict[tuple[str, str], StyleProfile]
) -> StyleProfile | None:
    """Past layouts are per date (SectionConfig.eras); `profiles` holds the current one."""
    section = get_section(pdf.provincia, pdf.seccion)
    if section is not None and section.eras:
        return section.style_for(pdf.fecha, pdf.pdf_path)
    return profiles.get((pdf.provincia, pdf.seccion))


def _coverage(
    pdf: ScrapedPdf,
    items: list[Item],
    profiles: dict[tuple[str, str], StyleProfile],
    pages: list[int] | None,
) -> Coverage | None:
    """A failed measurement must not lose a good split."""
    try:
        profile = _profile_for(pdf, profiles)
        if profile is None:
            return None
        band = threshold_for(pdf.provincia, pdf.seccion)
        return measure_coverage(
            pdf.pdf_path, items, profile, pages, band.not_a_notice, band.page_without_notices
        )
    except Exception as exc:
        log.warning("Coverage %s/%s %s: %s", pdf.provincia, pdf.seccion, pdf.fecha, exc)
        return None


def _parse_boletin(
    pdf: ScrapedPdf,
    profiles: dict[tuple[str, str], StyleProfile],
    pages: list[int] | None,
) -> list[Item] | None:
    """Parse a PDF into Items using the appropriate StyleProfile. Returns None if no profile."""
    profile = _profile_for(pdf, profiles)
    if profile is None:
        log.warning(
            "No profile for (%s, %s) - skipping parse. "
            "Calibrate gaceta/sources/%s.py to enable extraction.",
            pdf.provincia,
            pdf.seccion,
            pdf.provincia,
        )
        return None
    return GacetaParser(profile).split(pdf.pdf_path, pages=pages)


def _inputs_for(
    item_ids: list[tuple[str, Item]],
    provincia: str,
    seccion: str,
    fecha: date | None,
) -> tuple[list[ExtractionInput], list[str]]:
    """Classify items with the rules; returns (inputs for the LLM, item_ids skipped)."""
    inputs: list[ExtractionInput] = []
    skipped: list[str] = []
    for item_id, item in item_ids:
        item_type = classify(provincia, seccion, item.part, item.entity, item.body)
        if item_type == "skip":
            skipped.append(item_id)
            continue
        meta = {
            "provincia": provincia,
            "seccion": seccion,
            "fecha_boletin": fecha.isoformat() if fecha else None,
            "part": item.part or None,
            "entity": item.entity or None,
        }
        inputs.append(ExtractionInput(item_id, item_type, item.body or "", meta))
    return inputs, skipped


def _drop_republished(
    store: Store, inputs: list[ExtractionInput], provincia: str
) -> list[ExtractionInput]:
    """Keep one input per distinct notice; mark republications as 'duplicate'."""
    fresh: list[ExtractionInput] = []
    marks: list[tuple[str, str, str | None]] = []
    for inp in inputs:
        key = content_key(provincia, inp.item_type, (inp.meta or {}).get("entity"), inp.body)
        owner = store.claim_content_key(key, inp.item_id) if key else inp.item_id
        if owner == inp.item_id:
            fresh.append(inp)
        else:
            marks.append((inp.item_id, "duplicate", owner))
    store.mark_items_extracted(marks)
    if marks:
        log.info("Dedup %s: %d de %d ítems son republicaciones", provincia, len(marks), len(inputs))
    return fresh


def _record_outcomes(store: Store, outcomes: list[ExtractionOutcome]) -> int:
    """Store ok outcomes and mark statuses. Returns how many items are still pending.

    ok -> extractions + 'ok'; pending (batch) -> 'submitted'; non-transient error ->
    'failure' (paid, a rerun does not pay again); transient error (network, 5xx,
    429) -> left unmarked so the next run retries it.
    """
    marks: list[tuple[str, str, str | None]] = []
    left = 0
    for oc in outcomes:
        if oc.status == "ok":
            store.store_extraction(oc)
            marks.append((oc.item_id, "ok", None))
        elif oc.status == "pending":
            marks.append((oc.item_id, "submitted", oc.model))
        elif oc.transient:
            log.warning("Transient extraction error for item %s: %s", oc.item_id, (oc.error or "")[:200])
            left += 1
        else:
            log.debug("Extraction failure for item %s: %s", oc.item_id, oc.error)
            marks.append((oc.item_id, "failure", (oc.error or "")[:500]))
    store.mark_items_extracted(marks)
    return left


async def _extract_items(
    store: Store,
    item_ids: list[tuple[str, Any]],
    provincia: str,
    seccion: str,
    concurrency: int,
    *,
    fecha: date | None = None,
    settings: ExtractionSettings | None = None,
    run_id: str = "pipeline",
) -> int:
    """Classify + extract items with gaceta.extraction and store results.

    Returns the number of items still pending (transient errors, or submitted to a
    provider batch that `gaceta extract-collect` has not collected yet).
    """
    settings = settings or ExtractionSettings.from_env()
    inputs, skipped = _inputs_for(item_ids, provincia, seccion, fecha)
    store.mark_items_extracted([(item_id, "skipped", "rules: skip") for item_id in skipped])
    inputs = _drop_republished(store, inputs, provincia)
    if not inputs:
        return 0
    if settings.mode == "batch":
        jobs = JobStore(con=store.connection)
        outcomes = await submit_batch(inputs, settings.model, jobs, run_id, output_mode=settings.output_mode)
    else:
        outcomes = await extract_live(
            inputs,
            settings.model,
            concurrency=concurrency,
            output_mode=settings.output_mode,
            grounding_retry=settings.grounding_retry,
            min_interval_s=settings.min_interval_s,
        )
    left = _record_outcomes(store, outcomes)
    return left + sum(1 for oc in outcomes if oc.status == "pending")


async def collect_batches(store: Store, settings: ExtractionSettings | None = None) -> dict[str, int]:
    """Collect every submitted batch job (all models found in extraction_jobs).

    Stores finished outputs, marks failures, and closes boletines that have
    nothing pending anymore. Returns counts by status.
    """
    settings = settings or ExtractionSettings.from_env()
    jobs = JobStore(con=store.connection)
    models = [r[0] for r in store.connection.execute(
        "SELECT DISTINCT model FROM extraction_jobs WHERE status = 'pending' ORDER BY 1"
    ).fetchall()]
    counts: dict[str, int] = {}
    touched: set[str] = set()
    for model in models:
        outcomes = await collect_batch(model, jobs, None, output_mode=settings.output_mode)
        done = [oc for oc in outcomes if oc.status != "pending"]
        _record_outcomes(store, done)
        for oc in outcomes:
            counts[oc.status] = counts.get(oc.status, 0) + 1
            boletin_id = store.boletin_of_item(oc.item_id)
            if boletin_id:
                touched.add(boletin_id)
    for boletin_id in sorted(touched):
        if store.submitted_items(boletin_id) == 0 and not store.pending_extraction_items(boletin_id):
            store.set_boletin_status(boletin_id, "done")
    return counts


async def _process_boletin(
    store: Store,
    boletin_id: str,
    pdf: ScrapedPdf,
    profiles: dict[tuple[str, str], StyleProfile],
    concurrency: int,
    skip_extraction: bool,
    report: QualityRun,
    extraction: ExtractionSettings | None = None,
) -> None:
    status = store.get_boletin_status(boletin_id)
    if status == "done":
        return

    error_msg: str | None = None
    if status not in ("parsed", "extracted"):
        section = get_section(pdf.provincia, pdf.seccion)
        try:
            pages = _resolve_pages(pdf, section)
            n_pages = len(pages) if pages is not None else _pdf_page_count(pdf.pdf_path)
            items = _parse_boletin(pdf, profiles, pages)
            if items is None:
                store.set_boletin_status(boletin_id, "no_profile")
                report.add_event(
                    pdf.provincia,
                    pdf.fecha,
                    pdf.seccion,
                    "warning",
                    "no_profile",
                    "sin StyleProfile",
                )
                return
        except Exception as exc:
            log.error(
                "Parse error for %s/%s %s: %s",
                pdf.provincia,
                pdf.seccion,
                pdf.fecha,
                exc,
            )
            store.set_boletin_status(boletin_id, "error", str(exc))
            report.add_event(
                pdf.provincia,
                pdf.fecha,
                pdf.seccion,
                "error",
                "parse_error",
                str(exc),
            )
            return

        assert items is not None
        item_ids = []
        for item in items:
            item_id = store.insert_item_raw(boletin_id, item)
            item_ids.append((item_id, item))
        finding = report.add_section(
            provincia=pdf.provincia,
            fecha=pdf.fecha,
            seccion=pdf.seccion,
            items=items,
            n_pages=n_pages,
            pdf_sha256=report.hash_for(pdf.pdf_path),
            pdf_path=str(pdf.pdf_path),
            coverage=_coverage(pdf, items, profiles, pages),
        )
        error_msg = "; ".join(finding.messages) if finding.level == "error" else None
        store.set_boletin_status(boletin_id, "parsed", error_msg)
        log.info(
            "Parsed  %s/%s %s -> %d items",
            pdf.provincia,
            pdf.seccion,
            pdf.fecha,
            len(item_ids),
        )
    else:
        # Split already stored by an earlier run (typically --solo-descarga).
        # This branch used to set item_ids = [], which fell through to "done"
        # below: a split-only run followed by a full run marked the boletín
        # done without ever calling the extractor. Load what is still pending.
        item_ids = store.pending_extraction_items(boletin_id)

    if skip_extraction:
        return
    if not item_ids:
        if store.submitted_items(boletin_id):
            return  # waiting for `gaceta extract-collect`
        store.set_boletin_status(boletin_id, "done", error_msg)
        return

    try:
        left = await _extract_items(
            store,
            item_ids,
            pdf.provincia,
            pdf.seccion,
            concurrency,
            fecha=pdf.fecha,
            settings=extraction,
            run_id=boletin_id,
        )
        if left:
            store.set_boletin_status(boletin_id, "parsed", f"{left} ítems pendientes de extracción")
            log.info("Extracted %s/%s %s (%d pendientes)", pdf.provincia, pdf.seccion, pdf.fecha, left)
        else:
            store.set_boletin_status(boletin_id, "done")
            log.info("Extracted %s/%s %s", pdf.provincia, pdf.seccion, pdf.fecha)
    except Exception as exc:
        log.error("Extraction error for %s/%s %s: %s", pdf.provincia, pdf.seccion, pdf.fecha, exc)
        store.set_boletin_status(boletin_id, "parsed", str(exc))


async def run(
    provincias: list[str],
    desde: date,
    hasta: date,
    seccion_filter: str | None,
    data_dir: Path,
    db_path: Path,
    concurrency: int,
    skip_download: bool,
    skip_extraction: bool,
    extraction: ExtractionSettings | None = None,
) -> QualityRun:
    profiles = style_profiles()
    if not skip_extraction:
        extraction = extraction or ExtractionSettings.from_env()
        log.info("Extracción: modelo=%s modo=%s", extraction.model, extraction.mode)
    sources = all_sources()
    report = QualityRun(provincias, desde, hasta)

    with Store(db_path) as store:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(300.0, connect=30.0),
            follow_redirects=True,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/136.0.0.0 Safari/537.36"
                )
            },
        ) as client:
            for provincia in provincias:
                source = sources.get(provincia)
                if source is None:
                    log.error("Unknown provincia: %s", provincia)
                    continue
                scraper = source.scraper()

                current = desde
                while current <= hasta:
                    if not skip_download:
                        try:
                            pdfs = await scraper.download_date(current, data_dir, client)
                        except Exception as exc:
                            log.error("Download error for %s %s: %s", provincia, current, exc)
                            for issue in scraper.issues:
                                report.add_scrape_issue(issue)
                            report.add_event(
                                provincia,
                                current,
                                None,
                                "error",
                                "download_error",
                                str(exc),
                            )
                            current += timedelta(days=1)
                            continue
                        issues = list(scraper.issues)
                    else:
                        pdfs = _find_existing_pdfs(data_dir, provincia, current)
                        issues = []

                    for issue in issues:
                        report.add_scrape_issue(issue)

                    if seccion_filter:
                        pdfs = [pdf for pdf in pdfs if pdf.seccion == seccion_filter]
                    present = {pdf.seccion for pdf in pdfs}
                    if not present:
                        report.note_day_without_pdfs(provincia, current, issues)
                    else:
                        configured = [
                            name
                            for name in source.sections
                            if seccion_filter is None or name == seccion_filter
                        ]
                        report.note_missing_sections(provincia, current, present, configured)

                    for pdf in pdfs:
                        boletin_id = store.upsert_boletin(
                            pdf.provincia, pdf.fecha, pdf.seccion, pdf.pdf_path
                        )
                        await _process_boletin(
                            store,
                            boletin_id,
                            pdf,
                            profiles,
                            concurrency,
                            skip_extraction,
                            report,
                            extraction,
                        )

                    current += timedelta(days=1)

        report.write_json(data_dir / "quality")
        store.insert_quality_rows(report.run_id, report.store_rows())

    log.info("Pipeline complete.")
    return report


def _find_existing_pdfs(data_dir: Path, provincia: str, fecha: date) -> list[ScrapedPdf]:
    """Enumerate already-downloaded PDFs for a given province/date."""
    prov_dir = provincia_month_dir(data_dir, provincia, fecha)
    if not prov_dir.exists():
        return []
    prefix = fecha.isoformat()
    results = []
    for path in sorted(prov_dir.glob(f"{prefix}-*.pdf")):
        seccion = path.stem.removeprefix(f"{prefix}-")
        results.append(ScrapedPdf(provincia, fecha, seccion, path))
    return results


def _resolve_date_range(
    desde: date | None,
    hasta: date | None,
    store: Store,
    provincias: list[str],
    seccion_filter: str | None,
    split_only: bool = False,
) -> tuple[date, date]:
    complete: tuple[str, ...] = ("done", "parsed") if split_only else ("done",)
    if desde is not None and hasta is not None:
        resolved_desde, resolved_hasta = desde, hasta
    elif desde is not None and hasta is None:
        resolved_desde, resolved_hasta = desde, date.today()
    elif desde is None and hasta is None:
        today = date.today()
        oldest_pending = store.get_oldest_pending_date(provincias, seccion_filter, complete)
        if oldest_pending is not None:
            resolved_desde = oldest_pending
            reason = "oldest pending boletin"
        else:
            latest_done = store.get_latest_done_date(provincias, seccion_filter, complete)
            if latest_done is not None:
                next_day = latest_done + timedelta(days=1)
                resolved_desde = next_day if next_day <= today else today
                reason = "latest done + 1 day"
            else:
                resolved_desde = date(today.year, 1, 1)
                reason = "first run (start of current year)"
        resolved_hasta = today
        log.info(
            "No date range provided. Incremental mode: desde=%s hasta=%s (%s)",
            resolved_desde,
            resolved_hasta,
            reason,
        )
    else:
        raise SystemExit("If you pass --hasta, you must also pass --desde.")

    if resolved_desde > resolved_hasta:
        raise SystemExit(
            f"Invalid date range: desde ({resolved_desde}) is after hasta ({resolved_hasta})."
        )

    return resolved_desde, resolved_hasta


def _resolve_provincias(provincia_options: list[str]) -> list[str]:
    if "todas" in provincia_options:
        return list(all_sources().keys())
    return provincia_options


def run_pipeline(
    provincia: list[str] | None = None,
    desde: date | None = None,
    hasta: date | None = None,
    seccion: str | None = None,
    db: Path | None = None,
    data_dir: Path | None = None,
    concurrency: int = 10,
    solo_descarga: bool = False,
    solo_extraccion: bool = False,
    verbose: bool = False,
    strict: bool = False,
    modelo: str | None = None,
    modo_extraccion: str | None = None,
) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        datefmt="%H:%M:%S",
    )

    if solo_descarga and solo_extraccion:
        raise SystemExit("`--solo-descarga` and `--solo-extraccion` are mutually exclusive.")
    if concurrency < 1:
        raise SystemExit("`--concurrency` must be >= 1.")

    provincia_options = provincia if provincia is not None else ["todas"]
    provincias = _resolve_provincias(provincia_options)
    db_path = db or Path(os.environ.get("BOLETIN_DB", "boletin_grafo.duckdb"))
    resolved_data_dir = data_dir or Path(os.environ.get("BOLETIN_DATA_DIR", "data"))

    with Store(db_path) as store:
        desde, hasta = _resolve_date_range(
            desde=desde,
            hasta=hasta,
            store=store,
            provincias=provincias,
            seccion_filter=seccion,
            split_only=solo_descarga,
        )

    skip_download = solo_extraccion
    skip_extraction = solo_descarga

    report = asyncio.run(
        run(
            provincias=provincias,
            desde=desde,
            hasta=hasta,
            seccion_filter=seccion,
            data_dir=resolved_data_dir,
            db_path=db_path,
            concurrency=concurrency,
            skip_download=skip_download,
            skip_extraction=skip_extraction,
            extraction=ExtractionSettings.from_env(model=modelo, mode=modo_extraccion),
        )
    )
    if strict and report.hard_failures():
        raise SystemExit(
            f"Quality check estricto: {len(report.hard_failures())} falla(s). "
            f"Ver {resolved_data_dir / 'quality'}."
        )


def run_extract_collect(db: Path | None = None, verbose: bool = False) -> dict[str, int]:
    """`gaceta extract-collect`: collect submitted provider batches into the DB."""
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        datefmt="%H:%M:%S",
    )
    db_path = db or Path(os.environ.get("BOLETIN_DB", "boletin_grafo.duckdb"))

    async def _go() -> dict[str, int]:
        with Store(db_path) as store:
            return await collect_batches(store)

    counts = asyncio.run(_go())
    log.info("extract-collect: %s", counts or "nada pendiente")
    return counts
