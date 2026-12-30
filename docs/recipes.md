# Recipes — pipeline de punta a punta

Guía operativa: descarga diaria, backfill y consultas DuckDB.
Para **calibrar un StyleProfile nuevo**, usá la skill del proyecto
(`.cursor/skills/calibrate-styleprofile/`) — no esta receta.

## Setup

```bash
cd gaceta/
uv sync
cp .env.example .env      # GEMINI_API_KEY (o Vertex — ver README.md)
```

---

## Receta 1 — Corrida diaria

Entrypoint de producción (no hay scheduler en el repo; llamarlo desde cron/launchd):

```bash
scripts/daily.sh                      # hoy, Nación + CABA + GBA + Córdoba, --strict
scripts/daily.sh 2026-12-07           # otra fecha
scripts/daily.sh --solo-descarga      # descarga + split + quality, sin LLM
```

`--strict` hace que la corrida termine con exit 1 si una sección con páginas
da 0 ítems, un PDF es la misma edición que otra fecha (hash), o falla una
descarga o un parseo. Secciones opcionales (CABA trimestrales/edictos) y días
sin edición quedan en WARN/INFO. El reporte queda en `data/quality/` y en la
tabla de quality de DuckDB. Sin `--strict` los mismos eventos se loguean pero el
exit es 0.

Modo incremental (sin fechas), también con `--strict`:

```bash
uv run python -m gaceta.cli --strict
```

Sin `--desde/--hasta`, modo incremental:
- retoma la fecha pendiente más vieja (`status != 'done'`), o
- el día siguiente al último `done`, o
- en DB vacía: **1 de enero del año actual**.
`--hasta` → hoy.

Provincias con perfil calibrado hoy: nacion, gba, caba, cordoba, neuquen
(ver `docs/calibration-status.md`). Todas las secciones extraen con
`gaceta.extraction` (ruteo por ítem; `skip` no llama al LLM). Modelo por
`--modelo` o `GACETA_EXTRACTION_MODEL` (default `google:gemini-3.5-flash-lite`).

```bash
uv run python -m gaceta.cli --provincia nacion \
  --desde 2026-05-16 --hasta 2026-05-16
```

Idempotente: `status='done'` se saltea.

---

## Receta 2 — Solo descargar (sin LLM)

```bash
uv run python -m gaceta.cli \
  --desde 2026-01-01 --hasta 2026-05-15 \
  --solo-descarga
```

PDFs en `data/{provincia}/{YYYY}/{MM}/{YYYY-MM-DD}-{seccion}.pdf`.
CABA: un PDF físico compartido por 6 secciones lógicas (dedup por URL en el scraper).

---

## Receta 3 — Solo extraer (PDFs ya descargados)

```bash
uv run python -m gaceta.cli \
  --desde 2026-01-01 --hasta 2026-05-15 \
  --solo-extraccion
```

---

## Receta 4 — Backfill (secuencial, alta concurrencia)

```bash
uv run python -m gaceta.cli \
  --desde 2025-01-01 --hasta 2026-05-15 \
  --solo-descarga

uv run python -m gaceta.cli \
  --desde 2025-01-01 --hasta 2026-05-15 \
  --solo-extraccion --concurrency 30
```

Nota: el backfill multi-época (2000/2010) necesita detección de era de formato
que aún no está — los perfiles históricos existen como constantes sin cablear
en `sources/*.py`.

---

## Receta 5 — Backfill paralelo por provincia

Cada provincia con su DuckDB para evitar conflictos de escritura:

```bash
uv run python -m gaceta.cli --desde 2016-01-01 --hasta 2026-05-15 --solo-descarga

BOLETIN_DB=data/nacion.duckdb   uv run python -m gaceta.cli \
    --provincia nacion   --desde 2016-01-01 --hasta 2026-05-15 --solo-extraccion &
BOLETIN_DB=data/caba.duckdb     uv run python -m gaceta.cli \
    --provincia caba     --desde 2016-01-01 --hasta 2026-05-15 --solo-extraccion &
BOLETIN_DB=data/gba.duckdb      uv run python -m gaceta.cli \
    --provincia gba      --desde 2016-01-01 --hasta 2026-05-15 --solo-extraccion &
BOLETIN_DB=data/cordoba.duckdb  uv run python -m gaceta.cli \
    --provincia cordoba  --desde 2016-01-01 --hasta 2026-05-15 --solo-extraccion &
BOLETIN_DB=data/neuquen.duckdb  uv run python -m gaceta.cli \
    --provincia neuquen  --desde 2016-01-01 --hasta 2026-05-15 --solo-extraccion &
wait
```

Merge:

```python
import duckdb

con = duckdb.connect("boletin_grafo.duckdb")
for provincia in ["nacion", "caba", "gba", "cordoba", "neuquen"]:
    con.execute(f"ATTACH 'data/{provincia}.duckdb' AS src")
    for tabla in ["boletines", "items_raw", "items_extraction", "extractions"]:
        con.execute(f"INSERT OR IGNORE INTO {tabla} SELECT * FROM src.{tabla}")
    con.execute("DETACH src")
con.close()
```

---

## Receta 6 — Gemini Batch API (volúmenes grandes)

Para volúmenes grandes: Batch API (~50% descuento, hasta ~24h de latencia) vía
PydanticAI `BatchModelRequests` (Gemini API o Anthropic):

```bash
uv run python -m gaceta.cli --provincia nacion --desde 2026-05-16 --hasta 2026-05-16 \
  --modelo anthropic:claude-haiku-5-5 --modo-extraccion batch   # envía; ítems quedan 'submitted'
uv run python -m gaceta.cli extract-collect --db boletin_grafo.duckdb  # repetir hasta que no quede nada
```

---

## Variables de entorno

| Variable | Default | Descripción |
|---|---|---|
| `GEMINI_API_KEY` | — | Extracción LLM (AI Studio) |
| `ANTHROPIC_API_KEY` / `OPENAI_API_KEY` | — | Si `--modelo` es anthropic:/openai: |
| `GACETA_EXTRACTION_MODEL` | `google:gemini-3.5-flash-lite` | Modelo `proveedor:modelo` |
| `GACETA_EXTRACTION_MODE` | `live` | `live` o `batch` |
| `GACETA_EXTRACTION_MIN_INTERVAL` | `0` | Segundos entre requests live (free tier ~7.5) |
| `GOOGLE_GENAI_USE_VERTEXAI` + project/location | — | Alternativa Vertex (ver README) |
| `BOLETIN_DB` | `boletin_grafo.duckdb` | Path DuckDB |
| `BOLETIN_DATA_DIR` | `data/` | Raíz de PDFs |

---

## Consultas DuckDB útiles

```sql
SELECT provincia, status, COUNT(*) FROM boletines GROUP BY 1, 2 ORDER BY 1, 2;

SELECT nombre, dni, COUNT(*) AS movimientos
FROM v_designaciones GROUP BY 1, 2 ORDER BY 3 DESC LIMIT 20;

SELECT convocante, COUNT(*) AS total
FROM v_licitaciones GROUP BY 1 ORDER BY 2 DESC;

SELECT schema_type, model, COUNT(*), SUM(cost_usd)
FROM extractions GROUP BY 1, 2 ORDER BY 3 DESC;
```
