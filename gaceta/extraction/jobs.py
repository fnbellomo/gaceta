"""Persistencia de corridas (live y batch) en DuckDB: tabla `extraction_jobs`.

Guarda por (item, modelo, versión de prompt/schema) el historial de mensajes de pydantic-ai
(para reanudar batches con `message_history`), el output validado, usage y costo.
Usar SIEMPRE una ruta explícita (p.ej. la DB del eval, no la de producción, salvo que se quiera).
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import duckdb

DDL = """
CREATE TABLE IF NOT EXISTS extraction_jobs (
    job_id VARCHAR PRIMARY KEY,
    run_id VARCHAR,
    item_id VARCHAR NOT NULL,
    item_type VARCHAR NOT NULL,
    schema_type VARCHAR NOT NULL,
    model VARCHAR NOT NULL,
    mode VARCHAR NOT NULL,           -- live | batch
    output_mode VARCHAR NOT NULL,    -- native | tool | auto
    schema_version VARCHAR NOT NULL,
    prompt_version VARCHAR NOT NULL,
    status VARCHAR NOT NULL,         -- pending | ok | error
    body VARCHAR,
    meta_json VARCHAR,
    messages_json VARCHAR,
    output_json VARCHAR,
    error VARCHAR,
    usage_json VARCHAR,
    cost_usd DOUBLE,
    grounding_json VARCHAR,
    created_at TIMESTAMP,
    updated_at TIMESTAMP
)
"""

COLS = ["job_id", "run_id", "item_id", "item_type", "schema_type", "model", "mode", "output_mode",
        "schema_version", "prompt_version", "status", "body", "meta_json", "messages_json", "output_json",
        "error", "usage_json", "cost_usd", "grounding_json", "created_at", "updated_at"]


def job_id(run_id: str, item_id: str, model: str) -> str:
    return f"{run_id}|{model}|{item_id}"


class JobStore:
    """Tabla `extraction_jobs`. Archivo propio (eval) o la conexión del Store del pipeline."""

    def __init__(self, db_path: str | Path | None = None, *, con: duckdb.DuckDBPyConnection | None = None) -> None:
        if (db_path is None) == (con is None):
            raise ValueError("JobStore: pasar db_path o con (uno solo)")
        self._owns = con is None
        if con is None:
            assert db_path is not None
            self.path: Path | None = Path(db_path)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            con = duckdb.connect(str(self.path))
        else:
            self.path = None
        self.con = con
        self.con.execute(DDL)

    def close(self) -> None:
        if self._owns:
            self.con.close()

    def upsert(self, row: dict[str, Any]) -> None:
        now = datetime.now(timezone.utc)
        r = {c: row.get(c) for c in COLS}
        for k in ("meta_json", "output_json", "usage_json", "grounding_json"):
            if r[k] is not None and not isinstance(r[k], str):
                r[k] = json.dumps(r[k], ensure_ascii=False, default=str)
        old = self.con.execute("SELECT created_at FROM extraction_jobs WHERE job_id = ?", [r["job_id"]]).fetchone()
        r["created_at"] = old[0] if old else now
        r["updated_at"] = now
        self.con.execute("DELETE FROM extraction_jobs WHERE job_id = ?", [r["job_id"]])
        self.con.execute(f"INSERT INTO extraction_jobs ({', '.join(COLS)}) VALUES ({', '.join('?' * len(COLS))})",
                         [r[c] for c in COLS])

    def rows(self, *, run_id: str | None = None, model: str | None = None, status: str | None = None) -> list[dict[str, Any]]:
        q, args = "SELECT * FROM extraction_jobs WHERE 1=1", []
        for col, val in (("run_id", run_id), ("model", model), ("status", status)):
            if val is not None:
                q += f" AND {col} = ?"
                args.append(val)
        cur = self.con.execute(q + " ORDER BY schema_type, item_id", args)
        names = [d[0] for d in cur.description]
        return [dict(zip(names, t)) for t in cur.fetchall()]
