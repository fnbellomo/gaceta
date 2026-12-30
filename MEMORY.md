# MEMORY.md

Documento vivo: decisión de arquitectura vigente + estado validado.
Detalle empírico de la evaluación PDF→MD: `eval/pdf2md_eval/results/SYNTHESIS.md`
(ese directorio no se incluye en la copia pública).
Cobertura por provincia: `docs/calibration-status.md`. **Actualizar cuando
cambie una decisión o se cierre un hallazgo grande.**

## Qué se está construyendo

Un grafo persona↔empresa↔cargo↔licitación a partir de los Boletines Oficiales
(Nación + provincias): proceso diario + backfill histórico con el mismo proceso.

## Decisión de arquitectura vigente

**Un solo motor de parseo:** PyMuPDF + `StyleProfile` calibrado por
provincia/sección (`gaceta/parser/`). Calibración asistida:
`.cursor/skills/calibrate-styleprofile/` + `suggest_profile()`.

MinerU + `eval/pdf2md_eval/llm_segmenter.py` quedan como **contingencia**, no
como camino de producción: útiles si una fuente resulta inestable de calibrar,
o como señal de QA ante drift. Medido: parser custom ~0.25s/página vs ~20s/página
MinerU; MinerU tampoco resuelve detección de era de formato (necesaria para
backfill).

## Estado validado hoy

- **Nación:** segmentación 12/12 en QA independiente
  (`eval/pdf2md_eval/results/fase_nacion_qa.md`). Filtro `"nuevos"`/`"anteriores"`
  y mojibake `DICTÁMENES DE EVALUACIÓN` corregidos. Perfiles 2000/2010 como
  constantes sin cablear. **Scraper corregido (2026-07-27):** el
  date-selection (`/edicion/actualizar/{fecha}`) mandaba ISO en vez de
  `DD-MM-YYYY`; se ignoraba en silencio y siempre devolvía la edición de
  "hoy" — verificado con md5 idéntico en 8 días de descarga. Si el QA
  independiente de arriba se corrió con el scraper viejo para fechas
  distintas de "hoy", puede estar validando la misma edición repetida — vale
  la pena re-confirmar contra `data/nacion/` post-fix.
- **Tablas:** pérdida de contenido en el parser **corregida** (`_extract.py`).
- **GBA / CABA / Córdoba / Neuquén:** StyleProfiles 2026 cableados. CABA = 6
  secciones lógicas, `page_range` **detectado por contenido** desde
  2026-07-27 (ya no una constante — ver `docs/calibration-status.md`; el
  corte viejo rompía la mayoría de los días reales de una semana de QA).
  Neuquén = `page_range=range(1, 10)`. Detalle en `docs/calibration-status.md`.
- **Extractores LLM:** poco probados a escala; CABA/Neuquén sin `extractor=` wired.
- **Era de formato (2026-12-22):** hecha para 2014-2026. `SectionConfig.eras` elige el
  perfil por fecha; los diseños de 3-4 columnas usan `reading_order="stream"`.
  Las constantes `*_2000` / `*_2010` siguen sin cablear.
- **Ground truth no-Nación:** deuda — extender el método de `fase_nacion_qa.md`
  a **GBA judicial/segunda** (443 items).
- **QA de scrapers semana 2026-07-20/27:** cobertura + hallazgos completos en
  `docs/calibration-status.md`. GBA: el listado sin filtro muestra 5
  ediciones; desde 2026-12-08 el scraper lo filtra por fecha y llega a
  cualquier día. Neuquén/Córdoba: sin
  hallazgos, scrapers funcionando como se espera.
- **Split en días reales (2026-11-30):** Nación, CABA, GBA y Córdoba,
  2026-11-24..30, descarga → parse → split, sin LLM. 58 PDF con SHA-256
  distintos. Quality check en `gaceta/pipeline/quality.py` (`--strict`).
  Detalle en `docs/calibration-status.md`.
- **Cierre descarga + split (2026-12-08):** corrida diaria = `scripts/daily.sh`
  (4 boletines, `--strict`). Bordes de perfil resueltos (masthead Córdoba,
  colofón GBA, firmas CABA, CABA trimestrales). Nación: backoff para 429 y
  "sin edición" cuando el sitio sirve la edición anterior.
- **Prueba de backfill 2014/2018/2022 (2026-12-21):** la descarga histórica anda en las
  4 jurisdicciones. Con los perfiles por fecha el split da 5.904 de 5.905 avisos en Nación
  2014-2016 y exacto en 2017-2025. Un conteo parecido no prueba nada: con columnas
  cruzadas también daba. Detalle, volumen y costo: `docs/backfill-smoke.md`.
- **Texto perdido (2026-12-22):** contar ítems no alcanza. Con conteos normales, GBA oficial
  perdía TODAS las transferencias de fondo de comercio (~25 por día), Córdoba legislación su
  primer acto, y Córdoba sociedades los fondos de comercio. `pipeline/coverage.py` compara el
  texto del PDF con los ítems en cada corrida: cualquier tramo afuera es WARNING, ~una página
  es ERROR. Lo parseado antes de esta fecha hay que volver a parsearlo.
- **Texto en el aviso equivocado (2026-12-22):** la cobertura no lo ve. Córdoba municipalidades
  arma la página en franjas de dos columnas y se leía la columna izquierda entera: mezclaba
  actos de municipios distintos. `StyleProfile.banded=True` lee franja por franja. Control:
  ítems == cierres impresos ("N días - Nº …"). NO usar en Córdoba sociedades: es texto corrido.
- **Sección equivocada con conteo exacto (2026-12-22):** Nación con el perfil de otra época da
  el conteo justo (lo dan los marcadores) pero `part` sale mal, y de `part` depende qué va al
  LLM. Al validar una época, mirar también los nombres de sección.
- **Dedup de republicaciones (2026-12-21):** el LLM se paga una vez por aviso
  (`gaceta/extraction/dedup.py`, 26,7 % de los ítems 2026 eran repetidos).
- **`data/` reorganizado (2026-07-27):** de `data/{prov}/{fecha}-{seccion}.pdf`
  (plano) a `data/{prov}/{YYYY}/{MM}/{fecha}-{seccion}.pdf` — a escala de
  backfill (~20 años × ~300 días × hasta 6 secciones) un directorio plano por
  provincia queda inmanejable para `ls`/glob y para git. `data/` pasa a ser
  **gitignored** (cache operacional, regenerable con el scraper) — ya no
  fuente de verdad ni fixture de tests. `provincia_month_dir`/`dated_pdf_path`
  en `gaceta/scrapers/base.py` son el único lugar que sabe construir esta
  ruta; los scrapers nunca asumen que el directorio existe (`mkdir(parents=True,
  exist_ok=True)` en cada nivel). Las PDFs que tests/`eval/` necesitan de forma
  permanente se movieron a `tests/fixtures/{prov}/` (plano, sin año/mes,
  versionado normalmente — separado del cache operacional).

## Mapa

```
gaceta/                    # este proyecto
  gaceta/                  # parser, sources, scrapers, pipeline, cli, extraction
  data/{provincia}/{YYYY}/{MM}/   # cache del scraper, gitignored, regenerable
  docs/                    # recipes.md, calibration-status.md
  eval/                    # harness QA
  notebooks/               # demo.ipynb, pipeline_smoke.ipynb
  tests/
    fixtures/              # muestra pública chica; el set completo de tests/eval no está en este repo
  .cursor/skills/calibrate-styleprofile/   # .claude/skills/ → symlink
```

## Próximos pasos

1. ~~Contaminación de entity en Nación~~ / ~~calibrar GBA/CABA/Córdoba/Neuquén~~
2. ~~`page_range` dinámico CABA~~ / ~~fix date-selection scraper Nación~~
   (2026-07-27, ver QA de scrapers en `docs/calibration-status.md`)
3. Correr extractores sobre Nación validada + QA de campos estructurados
4. Pipeline punta a punta unos días reales (`gaceta.cli`)
5. Ground truth no-circular GBA judicial/segunda
6. Detección de era de formato
7. Backfill GBA más allá de ~5 ediciones si hace falta (paginación /
   endpoint distinto en `ediciones-anteriores`)
