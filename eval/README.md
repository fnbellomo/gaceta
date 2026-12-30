# gaceta/eval — pdf2md-eval

Harness de evaluacion empirica de soluciones PDF-to-Markdown para el pipeline de
Boletines Oficiales argentinos (ver `../CLAUDE.md` y `../MEMORY.md` para el
contexto del monorepo y la decision de arquitectura vigente). Vive dentro de
`gaceta/` (antes era el proyecto separado `bo/`) porque es el harness de
validacion del parser de `gaceta/gaceta/parser/`, no un proyecto aparte.
Compara la implementacion custom de `gaceta` contra Docling, MinerU, pymupdf4llm y
Gemini vision sobre paginas reales, con metricas propias en vez de benchmarks
publicados (que no resistieron verificacion en el research inicial).

**Empezar por**: `pdf2md_eval/results/SYNTHESIS.md` - resume los hallazgos de las 4
fases y la recomendacion de arquitectura resultante.

Esta copia publica **no incluye** `pdf2md_eval/ground_truth/` ni
`pdf2md_eval/results/`: son derivados de boletines publicos, pero los edictos
traen emails y datos de terceros, y `results/raw/` es voluminoso. Tampoco
incluye los PDFs completos de `tests/fixtures/{provincia}/`. Los tests
unitarios de `eval/tests/` corren sin esos datos; `test_heading_filter.py`
skipea el caso que lee `results/raw/`. Los scripts de evaluacion si los
necesitan.

## Estructura

```
pdf2md_eval/
  corpus.py              # paginas de PDFs reales usadas como corpus (PILOT_CORPUS, FASE2_CORPUS)
  ground_truth/           # texto de referencia por pagina (bootstrapeado, ver metodo en cada JSON)
  adapters/                # una clase por candidato, interfaz comun en base.py
  metrics.py               # CER/WER + score de orden de lectura
  run_eval.py              # corre corpus x candidatos, vuelca a results/{fase1,fase2}.csv
  results/                 # hallazgos por fase (fase0..fase3_findings.md) + SYNTHESIS.md
tools/
  docling_env/              # Docling vive en su propio venv Python 3.13 (conflicto de deps con gaceta)
  mineru_env/                # idem para MinerU
scripts/
  build_ground_truth.py       # ground truth Fase 0/1 (bootstrapeado del baseline calibrado)
  build_ground_truth_fase2.py  # ground truth Fase 2 (bootstrapeado de Gemini vision)
```

El script de Fase 3 (`run_fase3_downstream.py`) se quitó: usaba el extractor
viejo (`gaceta.extractor.agents`, un agente por sección). Ese paquete se
reemplazó por `gaceta.extraction` (`build_agent` por tipo de ítem).

## Por que Docling y MinerU estan en entornos separados

Ambos traen un stack pesado (torch, transformers) que no resuelve bajo Python 3.14 con
el pin `typer>=0.25.1` de `gaceta` (dependencia de este proyecto). Se aislaron en
`tools/{docling,mineru}_env/`, proyectos `uv` independientes en Python 3.13, invocados
via subprocess desde sus adapters respectivos (`adapters/docling_adapter.py`,
`adapters/mineru_adapter.py`).

## Correr la evaluacion

```bash
uv sync
export GEMINI_API_KEY=...          # o dejar que los adapters lo lean de ../.env

uv run python -m pdf2md_eval.run_eval          # Fase 1: corpus de Nacion (calibrado)
uv run python -m pdf2md_eval.run_eval fase2    # Fase 2: GBA/CABA/Cordoba/Neuquen + historico
```

### Usar Vertex AI en vez del free tier de AI Studio

El free tier de `GEMINI_API_KEY` (AI Studio) se agota rapido corriendo evaluaciones en
bulk (20 requests/dia para `gemini-3.5-flash`, 0 para `gemini-2.0-flash` en algunos
proyectos). `GeminiVlmAdapter` y los extractores reales de `gaceta` (ver
`../README.md`) soportan Vertex AI con las mismas 3 variables de entorno:

```bash
export GOOGLE_GENAI_USE_VERTEXAI=true
export GOOGLE_CLOUD_PROJECT=<tu-project-id>
export GOOGLE_CLOUD_LOCATION=us-central1
gcloud auth application-default login   # o GOOGLE_APPLICATION_CREDENTIALS a un service account
```

Sin estas variables, el comportamiento actual (AI Studio) no cambia.

## Testing

```bash
uv run pytest tests/
uv run ruff check pdf2md_eval/ scripts/ tests/
uv run ruff format pdf2md_eval/ scripts/ tests/
```
