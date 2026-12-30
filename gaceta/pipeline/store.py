"""
DuckDB-backed store for the Boletín Grafo pipeline.

Schema (four layers):
  1. boletines    — one row per PDF, tracks download/parse/extract status
                     ('parsed' = split stored, LLM extraction still pending;
                     'done' = extraction finished, or the section has no
                     extractor)
     items_extraction — one row per item the extractor already handled:
                     ok / failure (paid, not retried) / skipped (rules: no LLM)
                     / submitted (in a provider batch, see extraction_jobs)
                     / duplicate (same notice republished; `reason` = item_id of
                     the original, whose extraction applies to both).
                     Items of a 'parsed' boletín without a row here are pending.
  2. items_raw    — parsed Item objects from GacetaParser.split()
  3. extractions  — one row per item: gaceta.extraction output (JSON, typed by
                     item_type/schema_type) + grounding, usage, cost, versions.
     extraction_jobs — batch jobs (message histories) for `gaceta extract-collect`.
  4. v_extractions / v_designaciones / v_licitaciones / v_sociedades — SQL views
                     over `extractions` for downstream queries.

Migration (2026-12-09): the per-section tables personas / designaciones /
licitaciones / sociedades / sociedades_personas from the old gaceta.extractor
are no longer created or written. Existing DBs keep them (empty); drop them by
hand if wanted, see docs/migrations/2026-12-09-extractions.md.

All primary keys are UUID (TEXT in DuckDB, generated in Python).

Usage::

    with Store("boletin_grafo.duckdb") as store:
        boletin_id = store.upsert_boletin("nacion", date(2026, 1, 15), "segunda", "/path.pdf")
        store.set_boletin_status(boletin_id, "parsed")
"""

from __future__ import annotations

import json
import uuid
from datetime import date, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

import duckdb

from gaceta.parser.schemas import Item

if TYPE_CHECKING:
    from gaceta.extraction import ExtractionOutcome

_DDL = """
CREATE TABLE IF NOT EXISTS boletines (
    id          TEXT PRIMARY KEY,
    provincia   TEXT NOT NULL,
    fecha       DATE NOT NULL,
    seccion     TEXT NOT NULL,
    pdf_path    TEXT,
    status      TEXT NOT NULL DEFAULT 'pending',
    downloaded_at TIMESTAMP,
    error_msg   TEXT
);

CREATE UNIQUE INDEX IF NOT EXISTS boletines_uniq
    ON boletines (provincia, fecha, seccion);

CREATE TABLE IF NOT EXISTS items_raw (
    id          TEXT PRIMARY KEY,
    boletin_id  TEXT NOT NULL REFERENCES boletines(id),
    part        TEXT,
    subpart     TEXT,
    entity      TEXT,
    body        TEXT,
    final_line  TEXT,
    from_page   INTEGER,
    to_page     INTEGER
);

-- Separate table, not a column on items_raw: DuckDB refuses ALTER TABLE on a
-- table other tables reference by FK (old DBs still have designaciones etc.),
-- so CREATE IF NOT EXISTS is the migration for existing DBs.
CREATE TABLE IF NOT EXISTS items_extraction (
    item_id      TEXT PRIMARY KEY,
    status       TEXT NOT NULL,
    reason       TEXT,
    extracted_at TIMESTAMP
);

-- One row per distinct notice: the first item seen with that content
-- (gaceta.extraction.dedup.content_key). Republications point to it.
CREATE TABLE IF NOT EXISTS content_keys (
    content_key  TEXT PRIMARY KEY,
    item_id      TEXT NOT NULL
);

-- No FK to items_raw on purpose (DuckDB refuses ALTER on referenced tables).
CREATE TABLE IF NOT EXISTS extractions (
    item_id         TEXT PRIMARY KEY,
    item_type       TEXT NOT NULL,
    schema_type     TEXT NOT NULL,
    schema_version  TEXT NOT NULL,
    prompt_version  TEXT NOT NULL,
    model           TEXT NOT NULL,
    mode            TEXT NOT NULL,
    output_json     JSON NOT NULL,
    grounding_json  JSON,
    usage_json      JSON,
    cost_usd        DOUBLE,
    created_at      TIMESTAMP
);

CREATE TABLE IF NOT EXISTS quality (
    id              TEXT PRIMARY KEY,
    run_id          TEXT NOT NULL,
    kind            TEXT NOT NULL,
    provincia       TEXT NOT NULL,
    fecha           DATE,
    seccion         TEXT,
    level           TEXT NOT NULL,
    n_items         INTEGER,
    n_pages         INTEGER,
    items_per_page  DOUBLE,
    pct_short_body  DOUBLE,
    pct_no_entity   DOUBLE,
    pct_final_line  DOUBLE,
    n_long_entity   INTEGER,
    pdf_sha256      TEXT,
    duplicate_of    DATE,
    message         TEXT,
    created_at      TIMESTAMP
);
"""

# Views are recreated on every open, so changing them needs no migration.
_VIEWS = """
CREATE OR REPLACE VIEW v_extractions AS
SELECT e.item_id, e.item_type, e.schema_type, e.model, e.schema_version, e.prompt_version,
       e.output_json, e.grounding_json, e.cost_usd, e.created_at,
       b.provincia, b.fecha, b.seccion, i.part, i.entity, i.from_page, i.to_page
FROM extractions e
JOIN items_raw i ON i.id = e.item_id
JOIN boletines b ON b.id = i.boletin_id;

CREATE OR REPLACE VIEW v_publicaciones AS
SELECT i.id AS item_id,
       CASE WHEN x.status = 'duplicate' THEN x.reason ELSE i.id END AS canonical_item_id,
       b.provincia, b.fecha, b.seccion, i.from_page, i.to_page
FROM items_raw i
JOIN boletines b ON b.id = i.boletin_id
LEFT JOIN items_extraction x ON x.item_id = i.id;

CREATE OR REPLACE VIEW v_designaciones AS
SELECT v.item_id, v.provincia, v.fecha, v.seccion,
       v.output_json->>'$.acto.tipo'    AS tipo_acto,
       v.output_json->>'$.acto.numero'  AS numero_acto,
       v.output_json->>'$.acto.fecha'   AS fecha_acto,
       v.output_json->>'$.acto.emisor_organismo' AS emisor_organismo,
       v.output_json->>'$.acto.emisor_cargo'     AS emisor_cargo,
       m->>'$.persona.nombre'           AS nombre,
       m->>'$.persona.dni'              AS dni,
       m->>'$.persona.cuit_cuil'        AS cuit_cuil,
       m->>'$.tipo'                     AS tipo_movimiento,
       m->>'$.cargo'                    AS cargo,
       m->>'$.unidad'                   AS unidad,
       m->>'$.desde'                    AS desde
FROM v_extractions v, unnest(json_extract(v.output_json, '$.movimientos[*]')) AS t(m)
WHERE v.schema_type = 'acto_designacion';

CREATE OR REPLACE VIEW v_licitaciones AS
SELECT v.item_id, v.provincia, v.fecha, v.seccion,
       v.output_json->>'$.evento'              AS evento,
       v.output_json->>'$.convocante'          AS convocante,
       v.output_json->>'$.tipo_procedimiento'  AS tipo_procedimiento,
       v.output_json->>'$.numero'              AS numero,
       v.output_json->>'$.expediente'          AS expediente,
       v.output_json->>'$.objeto'              AS objeto,
       v.output_json->>'$.presupuesto_oficial' AS presupuesto_oficial,
       v.output_json->>'$.fecha_apertura'      AS fecha_apertura,
       v.output_json->>'$.lugar_apertura'      AS lugar_apertura
FROM v_extractions v
WHERE v.schema_type = 'licitacion';

CREATE OR REPLACE VIEW v_sociedades AS
SELECT v.item_id, v.provincia, v.fecha, v.seccion, v.schema_type,
       v.output_json->>'$.razon_social'    AS razon_social,
       v.output_json->>'$.tipo_societario' AS tipo_societario,
       v.output_json->>'$.cuit'            AS cuit,
       v.output_json->>'$.domicilio_sede'  AS domicilio_sede,
       v.output_json->>'$.capital'         AS capital,
       v.output_json->>'$.objeto_inicio'   AS objeto_inicio,
       json_array_length(v.output_json, '$.autoridades') AS n_autoridades
FROM v_extractions v
WHERE v.schema_type IN ('sociedad_constitucion', 'sociedad_acto');
"""


def _dumps(value: Any) -> str | None:
    return None if value is None else json.dumps(value, ensure_ascii=False, default=str)


def _uid() -> str:
    return str(uuid.uuid4())


class Store:
    """Thin wrapper around a DuckDB connection with typed insert/query helpers."""

    def __init__(self, path: Path | str = "boletin_grafo.duckdb") -> None:
        self._con: duckdb.DuckDBPyConnection = duckdb.connect(str(path))
        self._init_tables()

    def _init_tables(self) -> None:
        self._con.executemany("", [])  # no-op to ensure connection is alive
        for statement in _DDL.strip().split(";"):
            stmt = statement.strip()
            if stmt:
                self._con.execute(stmt)
        for statement in _VIEWS.strip().split(";"):
            stmt = statement.strip()
            if stmt:
                self._con.execute(stmt)

    @property
    def connection(self) -> duckdb.DuckDBPyConnection:
        """Shared connection (the batch JobStore writes extraction_jobs in the same DB)."""
        return self._con

    def close(self) -> None:
        self._con.close()

    def __enter__(self) -> "Store":
        return self

    def __exit__(self, *args: Any) -> None:
        self.close()

    # ------------------------------------------------------------------
    # Boletines
    # ------------------------------------------------------------------

    def upsert_boletin(
        self,
        provincia: str,
        fecha: date,
        seccion: str,
        pdf_path: str | Path | None = None,
    ) -> str:
        """Insert or return existing boletin row. Returns UUID."""
        existing = self._con.execute(
            "SELECT id FROM boletines WHERE provincia=? AND fecha=? AND seccion=?",
            [provincia, fecha, seccion],
        ).fetchone()
        if existing:
            row_id: str = existing[0]
            if pdf_path is not None:
                self._con.execute(
                    "UPDATE boletines SET pdf_path=? WHERE id=?", [str(pdf_path), row_id]
                )
            return row_id
        row_id = _uid()
        self._con.execute(
            """INSERT INTO boletines (id, provincia, fecha, seccion, pdf_path,
               status, downloaded_at)
               VALUES (?, ?, ?, ?, ?, 'downloaded', ?)""",
            [row_id, provincia, fecha, seccion, str(pdf_path) if pdf_path else None, datetime.now()],
        )
        return row_id

    def set_boletin_status(
        self, boletin_id: str, status: str, error_msg: str | None = None
    ) -> None:
        self._con.execute(
            "UPDATE boletines SET status=?, error_msg=? WHERE id=?",
            [status, error_msg, boletin_id],
        )

    def get_boletin_status(self, boletin_id: str) -> str | None:
        row = self._con.execute(
            "SELECT status FROM boletines WHERE id=?", [boletin_id]
        ).fetchone()
        return row[0] if row else None

    def list_pending(
        self, provincia: str | None = None, seccion: str | None = None
    ) -> list[dict[str, Any]]:
        """Return boletines not yet at 'done' status."""
        q = "SELECT id, provincia, fecha, seccion, pdf_path, status FROM boletines WHERE status != 'done'"
        params: list[Any] = []
        if provincia:
            q += " AND provincia=?"
            params.append(provincia)
        if seccion:
            q += " AND seccion=?"
            params.append(seccion)
        q += " ORDER BY fecha"
        rows = self._con.execute(q, params).fetchall()
        cols = ["id", "provincia", "fecha", "seccion", "pdf_path", "status"]
        return [dict(zip(cols, row)) for row in rows]

    def get_oldest_pending_date(
        self,
        provincias: list[str],
        seccion: str | None = None,
        complete_statuses: tuple[str, ...] = ("done",),
    ) -> date | None:
        """Return oldest date whose status is not in ``complete_statuses``.

        A split-only run (--solo-descarga) passes ("done", "parsed"): for it a
        parsed boletín is complete, otherwise incremental mode would restart
        from the first parsed day on every split-only run.
        """
        marks = ", ".join("?" for _ in complete_statuses)
        query = f"SELECT MIN(fecha) FROM boletines WHERE status NOT IN ({marks})"
        params: list[Any] = list(complete_statuses)
        if provincias:
            placeholders = ", ".join("?" for _ in provincias)
            query += f" AND provincia IN ({placeholders})"
            params.extend(provincias)
        if seccion:
            query += " AND seccion=?"
            params.append(seccion)
        row = self._con.execute(query, params).fetchone()
        return row[0] if row and row[0] is not None else None

    def get_latest_done_date(
        self,
        provincias: list[str],
        seccion: str | None = None,
        complete_statuses: tuple[str, ...] = ("done",),
    ) -> date | None:
        """Return latest date successfully processed in the selected scope."""
        marks = ", ".join("?" for _ in complete_statuses)
        query = f"SELECT MAX(fecha) FROM boletines WHERE status IN ({marks})"
        params: list[Any] = list(complete_statuses)
        if provincias:
            placeholders = ", ".join("?" for _ in provincias)
            query += f" AND provincia IN ({placeholders})"
            params.extend(provincias)
        if seccion:
            query += " AND seccion=?"
            params.append(seccion)
        row = self._con.execute(query, params).fetchone()
        return row[0] if row and row[0] is not None else None

    # ------------------------------------------------------------------
    # Items raw
    # ------------------------------------------------------------------

    def insert_item_raw(self, boletin_id: str, item: Item) -> str:
        row_id = _uid()
        self._con.execute(
            """INSERT INTO items_raw
               (id, boletin_id, part, subpart, entity, body, final_line, from_page, to_page)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            [
                row_id, boletin_id, item.part, item.subpart, item.entity,
                item.body, item.final_line, item.from_page, item.to_page,
            ],
        )
        return row_id

    def pending_extraction_items(self, boletin_id: str) -> list[tuple[str, Item]]:
        """Stored items of a boletín the LLM extractor has not run on yet.

        Rebuilt from items_raw, so a later full run extracts what a split-only
        run left behind without re-downloading or re-splitting the PDF.
        """
        rows = self._con.execute(
            """SELECT i.id, i.part, i.subpart, i.entity, i.body, i.final_line,
                      i.from_page, i.to_page
               FROM items_raw i
               LEFT JOIN items_extraction e ON e.item_id = i.id
               WHERE i.boletin_id = ? AND e.item_id IS NULL
               ORDER BY i.from_page, i.to_page, i.id""",
            [boletin_id],
        ).fetchall()
        return [
            (
                row[0],
                Item(
                    part=row[1] or "",
                    subpart=row[2],
                    entity=row[3] or "",
                    body=row[4] or "",
                    final_line=row[5] or "",
                    from_page=row[6] or 0,
                    to_page=row[7] or 0,
                ),
            )
            for row in rows
        ]

    def mark_items_extracted(self, results: list[tuple[str, str, str | None]]) -> None:
        """Record ``(item_id, status, reason)`` for items the extractor ran on."""
        if not results:
            return
        now = datetime.now()
        self._con.executemany(
            """INSERT OR REPLACE INTO items_extraction (item_id, status, reason, extracted_at)
               VALUES (?, ?, ?, ?)""",
            [[item_id, status, reason, now] for item_id, status, reason in results],
        )

    def claim_content_key(self, key: str, item_id: str) -> str:
        """Return the item that owns ``key``, registering ``item_id`` if nobody does.

        A result equal to ``item_id`` means "extract it"; anything else is the
        original this item republishes. The claim is kept if the extraction fails
        on a transient error: the original stays pending and is retried.
        """
        row = self._con.execute(
            "SELECT item_id FROM content_keys WHERE content_key = ?", [key]
        ).fetchone()
        if row:
            return str(row[0])
        self._con.execute("INSERT INTO content_keys VALUES (?, ?)", [key, item_id])
        return item_id

    def submitted_items(self, boletin_id: str | None = None) -> int:
        """Items waiting in a provider batch (status 'submitted')."""
        q = (
            "SELECT count(*) FROM items_extraction e JOIN items_raw i ON i.id = e.item_id"
            " WHERE e.status = 'submitted'"
        )
        args: list[Any] = []
        if boletin_id is not None:
            q += " AND i.boletin_id = ?"
            args.append(boletin_id)
        row = self._con.execute(q, args).fetchone()
        return int(row[0]) if row else 0

    def boletin_of_item(self, item_id: str) -> str | None:
        row = self._con.execute("SELECT boletin_id FROM items_raw WHERE id = ?", [item_id]).fetchone()
        return row[0] if row else None

    def item_context(self, item_id: str) -> tuple[str, str, date] | None:
        """(provincia, seccion, fecha) of an item's boletín."""
        row = self._con.execute(
            """SELECT b.provincia, b.seccion, b.fecha FROM items_raw i
               JOIN boletines b ON b.id = i.boletin_id WHERE i.id = ?""",
            [item_id],
        ).fetchone()
        return (row[0], row[1], row[2]) if row else None

    # ------------------------------------------------------------------
    # Extractions (gaceta.extraction)
    # ------------------------------------------------------------------

    def store_extraction(self, outcome: ExtractionOutcome) -> None:
        """Persist one successful gaceta.extraction outcome (replaces a previous one)."""
        if outcome.status != "ok" or outcome.output is None:
            raise ValueError(f"store_extraction needs an ok outcome, got {outcome.status!r}")
        self._con.execute("DELETE FROM extractions WHERE item_id = ?", [outcome.item_id])
        self._con.execute(
            """INSERT INTO extractions
               (item_id, item_type, schema_type, schema_version, prompt_version, model, mode,
                output_json, grounding_json, usage_json, cost_usd, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            [
                outcome.item_id,
                outcome.item_type,
                outcome.schema_type,
                outcome.schema_version,
                outcome.prompt_version,
                outcome.model,
                outcome.mode,
                _dumps(outcome.output),
                _dumps(outcome.grounding),
                _dumps(outcome.usage),
                outcome.cost_usd,
                datetime.now(),
            ],
        )

    # ------------------------------------------------------------------
    # Quality
    # ------------------------------------------------------------------

    def insert_quality_rows(self, run_id: str, rows: list[dict[str, Any]]) -> None:
        """Persist one quality-check run. ``rows`` come from QualityRun.store_rows."""
        created = datetime.now()
        for row in rows:
            self._con.execute(
                """INSERT INTO quality
                   (id, run_id, kind, provincia, fecha, seccion, level,
                    n_items, n_pages, items_per_page, pct_short_body, pct_no_entity,
                    pct_final_line, n_long_entity, pdf_sha256, duplicate_of, message,
                    created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                [
                    _uid(),
                    run_id,
                    row["kind"],
                    row["provincia"],
                    row["fecha"],
                    row["seccion"],
                    row["level"],
                    row["n_items"],
                    row["n_pages"],
                    row["items_per_page"],
                    row["pct_short_body"],
                    row["pct_no_entity"],
                    row["pct_final_line"],
                    row["n_long_entity"],
                    row["pdf_sha256"],
                    row["duplicate_of"],
                    row["message"],
                    created,
                ],
            )
