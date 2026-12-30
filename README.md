# Gaceta

## English summary

Gaceta downloads Argentine official gazettes (*Boletines Oficiales*) for Nación,
CABA, Buenos Aires Province, Córdoba and Neuquén, parses each PDF into structured
items with PyMuPDF and a per-section `StyleProfile`, and extracts entities with an
LLM. Results land in DuckDB as a person / company / office / tender graph.
This public tree ships code, docs and a tiny PDF sample. Full test fixtures,
evaluation ground truth and pipeline outputs stay out of the repo.

## Qué es

Pipeline para bajar los Boletines Oficiales argentinos —Nación, CABA, Buenos
Aires, Córdoba y Neuquén—, parsearlos a ítems estructurados con PyMuPDF +
`StyleProfile`, y extraer entidades con un LLM. El resultado se guarda en DuckDB
como grafo persona / empresa / cargo / licitación.

El parseo de producción es un solo motor: PyMuPDF + un `StyleProfile` calibrado
por provincia, sección y época (`gaceta/parser/`, `gaceta/sources/`). La
extracción vive en `gaceta/extraction/`: reglas que clasifican cada ítem y un
agente PydanticAI por tipo de schema.

Estado de arquitectura: `MEMORY.md` y `docs/calibration-status.md`.
Comandos operativos: `docs/recipes.md`. Calibrar un perfil: skill
`.cursor/skills/calibrate-styleprofile/`.

## Instalación

Hace falta [uv](https://docs.astral.sh/uv/) y Python 3.14 (`requires-python` en
`pyproject.toml`).

```bash
uv sync
cp .env.example .env
# Completá GEMINI_API_KEY si vas a extraer con LLM.
```

La extracción (`gaceta.extraction`) usa por defecto `google:gemini-3.5-flash-lite`
en AI Studio (`GEMINI_API_KEY`). Se cambia con `--modelo` o
`GACETA_EXTRACTION_MODEL`. Para Vertex:

```bash
export GOOGLE_GENAI_USE_VERTEXAI=true
export GOOGLE_CLOUD_PROJECT=<project-id>
export GOOGLE_CLOUD_LOCATION=us-central1
# + ADC: gcloud auth application-default login
# En la CLI: --modelo google-vertex:<modelo>
```

## CLI

```bash
uv run python -m gaceta.cli --help
```

Flags reales:

| Flag | Qué hace |
|---|---|
| `--provincia` | Provincia a procesar. Se puede repetir. `todas` (default) = las cinco. |
| `--desde` / `--hasta` | Rango inclusive `YYYY-MM-DD`. Sin fechas: modo incremental. |
| `--seccion` | Filtra a una sección. |
| `--db` | DuckDB (`BOLETIN_DB`, default `boletin_grafo.duckdb`). |
| `--data-dir` | Raíz de PDFs (`BOLETIN_DATA_DIR`, default `data`). |
| `--concurrency` | Máximo de llamadas LLM concurrentes (default 10). |
| `--solo-descarga` | Descarga + split + quality check, sin LLM. |
| `--solo-extraccion` | Saltea la descarga; parsea y extrae PDFs ya presentes. |
| `--modelo` | `proveedor:modelo`. |
| `--modo-extraccion` | `live` (default) o `batch`. |
| `--strict` | Exit 1 si hay fallas duras de quality. |
| `--verbose` / `-v` | Log debug. |

Subcomando: `extract-collect` recoge batches enviados con `--modo-extraccion batch`.

```bash
# Un día, una provincia
uv run python -m gaceta.cli --provincia nacion --desde 2026-05-16 --hasta 2026-05-16

# Solo PDFs / solo LLM
uv run python -m gaceta.cli --provincia nacion --desde 2026-05-16 --hasta 2026-05-16 --solo-descarga
uv run python -m gaceta.cli --provincia nacion --desde 2026-05-16 --hasta 2026-05-16 --solo-extraccion
```

Corrida diaria de producción (Nación + CABA + GBA + Córdoba, `--strict`; Neuquén
no entra en este script):

```bash
scripts/daily.sh                      # hoy
scripts/daily.sh 2026-12-07           # otra fecha
scripts/daily.sh --solo-descarga      # sin LLM
```

Sin `--desde`/`--hasta`, el modo incremental retoma la fecha pendiente más vieja,
o el día siguiente al último `done`, o el 1 de enero del año actual si la DB está
vacía.

## De un PDF a ítems, hasta donde llega hoy

La CLI trabaja por **provincia + fecha**. No hay un comando que reciba un PDF
arbitrario por ruta.

Con `--solo-extraccion`, el orquestador busca PDFs ya presentes en:

```
data/{provincia}/{YYYY}/{MM}/{YYYY-MM-DD}-{seccion}.pdf
```

Ese layout lo arma `provincia_month_dir()` en `gaceta/scrapers/base.py`. CABA
guarda un PDF físico por día; las seis secciones lógicas apuntan al mismo
archivo.

Para reproducir el split sin LLM, partiendo de un recorte que ya tengas:

```bash
mkdir -p data/nacion/2018/09
cp tests/fixtures/historic/nacion-2018-09-18-segunda.pdf \
   data/nacion/2018/09/2018-09-18-segunda.pdf

# --solo-descarga parsea sin LLM, pero el scraper de Nación igual pega
# GET /edicion/actualizar/{fecha} aunque el PDF ya esté en cache.
# --solo-extraccion no descarga, pero sí llama al LLM.
uv run python -m gaceta.cli \
  --provincia nacion --desde 2018-09-18 --hasta 2018-09-18 \
  --seccion segunda --solo-descarga
```

El parser también se puede usar directo, sin CLI ni DuckDB:

```bash
uv run python - <<'PY'
from datetime import date
from gaceta.parser import GacetaParser
from gaceta.sources.registry import get_section

pdf = "tests/fixtures/historic/nacion-2018-09-18-segunda.pdf"
style = get_section("nacion", "segunda").style_for(date(2018, 9, 18))
items = GacetaParser(style).split(pdf)
print(len(items), items[0].entity if items else None)
PY
```

Eso cubre PDF → ítems. El grafo en DuckDB pide además la extracción LLM.

## Datos

Los PDFs salen de los sitios oficiales:

| Jurisdicción | URL base |
|---|---|
| Nación | https://www.boletinoficial.gob.ar |
| CABA | https://documentosboletinoficial.buenosaires.gob.ar/publico |
| Buenos Aires | https://boletinoficial.gba.gob.ar (`/ediciones-anteriores`) |
| Córdoba | https://boletinoficial.cba.gov.ar |
| Neuquén | https://boficial.neuquen.gov.ar (`/Boletines`) |

`data/` es cache operacional, regenerable, y no se versiona.

## Tests

```bash
uv run pytest tests/ -q
uv run ruff check gaceta tests
uv run mypy gaceta
```

Esta copia pública incluye solo una muestra de PDFs (menos de 1 MB) en
`tests/fixtures/historic/` y `tests/fixtures/coverage/`. Varios tests de
regresión, cobertura y scrapers necesitan el set completo
(`tests/fixtures/{nacion,caba,gba,cordoba,neuquen}/` y el resto de
`coverage/` / `historic/`), que vive en el monorepo privado. Esos tests fallan
acá por archivo faltante; no es un bug del parser.

El harness `eval/` es un proyecto uv aparte (`cd eval && uv sync && uv run pytest tests/`).
Sus tests unitarios no necesitan ground truth. `eval/tests/test_heading_filter.py`
skipea un caso si falta `eval/pdf2md_eval/results/raw/`. Los scripts de
evaluación (`run_eval`, ground truth, QA Nación) sí necesitan
`eval/pdf2md_eval/ground_truth/`, `eval/pdf2md_eval/results/` y los PDFs
completos de `tests/fixtures/{provincia}/`. Esos datos no se publican: salen de
boletines públicos, pero los edictos traen emails y datos de terceros, y
`results/raw/` es voluminoso.

## Estructura

```
gaceta/                 # parser, sources, scrapers, pipeline, cli, extraction
tests/                  # unitarios + regresiones; fixtures/ es una muestra
scripts/                # daily.sh, calibrate_profile.py, inspect_nacion.py
docs/                   # recipes, calibration-status, extraction, migrations
eval/                   # harness PDF→MD (proyecto uv aparte)
notebooks/              # pipeline_smoke.ipynb
.cursor/skills/         # calibración de StyleProfile
.claude/skills/         # symlink al skill de Cursor
```

## Limitaciones

- La extracción depende de una API de LLM (tokens). No hay modelo local cableado.
- No hay comando CLI que tome un PDF por ruta arbitraria.
- `--solo-descarga` con PDFs ya en cache igual consulta el sitio de Nación
  (`/edicion/actualizar/{fecha}`) antes de reusar el archivo.
- Los perfiles 2000/2010 existen como constantes en `gaceta/sources/` y no están
  cableados en `SectionConfig.eras`. Las eras 2014–2026 sí.
- `scripts/daily.sh` no incluye Neuquén.
- `docs/recipes.md` describe recetas vigentes; el cache de PDFs es
  `data/{provincia}/{YYYY}/{MM}/`, no un directorio plano.
- `eval/scripts/run_fase3_downstream.py` todavía importa `gaceta.extractor.agents`
  y `build_primera_agent` / `build_segunda_agent` / `build_tercera_agent`. Ese
  paquete se reemplazó por `gaceta.extraction` (un `build_agent` por tipo de
  ítem). El script no corre contra el código actual.
- Fixtures completos, ground truth de eval y DuckDB de trabajo no están en este
  repo.
- Algunos docs (`docs/landmark-eval.md`, partes de `docs/extraction-*.md`)
  citan notas de experimento en `.agent-tasks/`, que no se publican.

## Roadmap

1. Reproducibilidad: que todo el análisis corra partiendo de un solo PDF.
2. Destilar modelos locales para extraer sin tokens.
3. Visualizaciones y un servidor MCP para usar los datos.

## Licencia

MIT. Ver `LICENSE`.
