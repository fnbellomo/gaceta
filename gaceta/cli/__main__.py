"""Typer-based CLI for Boletin Grafo pipeline operations."""

from __future__ import annotations

import os
from datetime import date
from pathlib import Path
from typing import Annotated

import typer

from gaceta.pipeline.orchestrator import run_extract_collect, run_pipeline
from gaceta.sources.registry import all_sources

app = typer.Typer(
    add_completion=False,
    no_args_is_help=False,
    help="Boletin Grafo pipeline: scrape -> parse -> extract -> store.",
)


@app.callback(invoke_without_command=True)
def main(
    ctx: typer.Context,
    provincia: Annotated[
        list[str],
        typer.Option(
            "--provincia",
            help="Province(s) to process. Repeat the flag; use 'todas' for all.",
            case_sensitive=False,
        ),
    ] = ["todas"],
    desde: Annotated[
        str | None,
        typer.Option("--desde", help="Start date (inclusive), format YYYY-MM-DD."),
    ] = None,
    hasta: Annotated[
        str | None,
        typer.Option(
            "--hasta",
            help="End date (inclusive), format YYYY-MM-DD. Defaults to today when --desde is set.",
        ),
    ] = None,
    seccion: Annotated[
        str | None,
        typer.Option("--seccion", help="Filter to a specific section."),
    ] = None,
    db: Annotated[
        Path,
        typer.Option(
            "--db",
            help="Path to DuckDB file.",
            envvar="BOLETIN_DB",
        ),
    ] = Path(os.environ.get("BOLETIN_DB", "boletin_grafo.duckdb")),
    data_dir: Annotated[
        Path,
        typer.Option(
            "--data-dir",
            help="Directory for downloaded PDFs.",
            envvar="BOLETIN_DATA_DIR",
        ),
    ] = Path(os.environ.get("BOLETIN_DATA_DIR", "data")),
    concurrency: Annotated[
        int,
        typer.Option("--concurrency", min=1, help="Max concurrent LLM calls."),
    ] = 10,
    solo_descarga: Annotated[
        bool,
        typer.Option("--solo-descarga", help="Descarga + split + quality check, sin extracción LLM (ítems quedan en items_raw)."),
    ] = False,
    solo_extraccion: Annotated[
        bool,
        typer.Option(
            "--solo-extraccion",
            help="Skip download and run parse+extract on already-downloaded PDFs.",
        ),
    ] = False,
    verbose: Annotated[
        bool,
        typer.Option("--verbose", "-v", help="Enable debug logging."),
    ] = False,
    modelo: Annotated[
        str | None,
        typer.Option(
            "--modelo",
            help=(
                "Modelo de extracción 'proveedor:modelo' (default env GACETA_EXTRACTION_MODEL "
                "o google:gemini-3.5-flash-lite)."
            ),
        ),
    ] = None,
    modo_extraccion: Annotated[
        str | None,
        typer.Option(
            "--modo-extraccion",
            help="live (default) o batch (Batch API; después `gaceta extract-collect`).",
        ),
    ] = None,
    strict: Annotated[
        bool,
        typer.Option(
            "--strict",
            help=(
                "Exit 1 si una sección con páginas da 0 ítems, el PDF está "
                "duplicado en otra fecha, o falló la descarga o el parseo. "
                "0 páginas y una sección que a veces no se publica quedan en WARN."
            ),
        ),
    ] = False,
) -> None:
    if ctx.invoked_subcommand is not None:
        return
    if modo_extraccion not in (None, "live", "batch"):
        raise typer.BadParameter("--modo-extraccion debe ser live o batch.")
    allowed_provincias = set(all_sources().keys()) | {"todas"}
    invalid = sorted(set(provincia) - allowed_provincias)
    if invalid:
        raise typer.BadParameter(
            f"Invalid provincia values: {', '.join(invalid)}. "
            f"Expected one of: {', '.join(sorted(allowed_provincias))}."
        )
    if solo_descarga and solo_extraccion:
        raise typer.BadParameter("`--solo-descarga` and `--solo-extraccion` are mutually exclusive.")

    parsed_desde: date | None = None
    parsed_hasta: date | None = None
    try:
        parsed_desde = date.fromisoformat(desde) if desde else None
        parsed_hasta = date.fromisoformat(hasta) if hasta else None
    except ValueError as exc:
        raise typer.BadParameter("Dates must use ISO format YYYY-MM-DD.") from exc

    run_pipeline(
        provincia=provincia,
        desde=parsed_desde,
        hasta=parsed_hasta,
        seccion=seccion,
        db=db,
        data_dir=data_dir,
        concurrency=concurrency,
        solo_descarga=solo_descarga,
        solo_extraccion=solo_extraccion,
        verbose=verbose,
        strict=strict,
        modelo=modelo,
        modo_extraccion=modo_extraccion,
    )


@app.command("extract-collect")
def extract_collect(
    db: Annotated[
        Path,
        typer.Option("--db", help="Path to DuckDB file.", envvar="BOLETIN_DB"),
    ] = Path(os.environ.get("BOLETIN_DB", "boletin_grafo.duckdb")),
    verbose: Annotated[
        bool,
        typer.Option("--verbose", "-v", help="Enable debug logging."),
    ] = False,
) -> None:
    """Recoge los batches de extracción enviados con --modo-extraccion batch."""
    counts = run_extract_collect(db=db, verbose=verbose)
    typer.echo(f"extract-collect: {counts or 'nada pendiente'}")


if __name__ == "__main__":
    app()
