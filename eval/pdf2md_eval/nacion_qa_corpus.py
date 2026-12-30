"""Independent QA corpus for gaceta_baseline on Nacion - NOT the candidate-comparison
corpus (see corpus.py). PILOT_CORPUS's 6 pages have ground truth bootstrapped FROM
gaceta_baseline itself and eyeballed via render_bbox() - circular by construction
(see results/fase0_findings.md: "no es evidencia de que el baseline sea perfecto").

This corpus picks NEW pages from the same 3 already-available, calibrated PDFs
(gaceta/tests/fixtures/nacion/2026-05-20-{primera,segunda,tercera}.pdf, 65+101+39=205 pages),
excluding the 6 already used in PILOT_CORPUS, so ground truth here can be built
independently (Gemini vision + manual check - see scripts/build_ground_truth_nacion_qa.py)
without ever consulting gaceta_baseline's own output.

Two selection strategies:
- The 7 pages where pymupdf detects a real table (primera 55-59, segunda 65-66) -
  targeted, not random: these are exactly the pages that silently lost table content
  before the _extract.py fix (see gaceta/tests/test_extract_tables.py), so this is
  where we confirm the fix holds on real pages, not just the one used to find the bug.
  Ranges extended by one page on each side (54, 64) to avoid truncating an item whose
  entity header falls just outside the table page itself - confirmed empirically
  (splitting page 8 alone vs pages 7-8 together showed page 8 alone is a truncated
  continuation of an item that starts on page 7; the same check found no such issue
  for any of the randomly-sampled pages below).
- ~10 additional pages sampled uniformly at random (random.Random(42), roughly
  proportional to each section's page count) from the remaining pages, to get a
  representative (not hand-picked-for-interestingness) sample. One of those turned
  out to require the same fix: primera page 8 alone gives 0 items because it's a
  continuation of an item starting on page 7 - extended to pages 7-8 rather than
  discarded, since "does a multi-page item come through correctly" is itself worth
  testing (mirrors PILOT_CORPUS's nacion-primera-multipage-1).
"""

from __future__ import annotations

from .corpus import CorpusPage, nacion_pdf

NACION_QA_CORPUS: list[CorpusPage] = [
    # --- targeted: pages with a real pymupdf-detected table ---
    CorpusPage(
        id="nacion-qa-primera-tablas-1",
        pdf_path=nacion_pdf("2026-05-20-primera.pdf"),
        section="primera",
        from_page=54,
        to_page=59,
        content_type="mixed_tablas",
        note=(
            "6 paginas con multiples items (ENTE NACIONAL DE COMUNICACIONES, BANCO "
            "DE LA NACION ARGENTINA, 3x ADUANA, 2x BCRA); varias contienen tablas "
            "reales (tasas de interes/aranceles) detectadas por pymupdf.find_tables() "
            "en paginas 55/56/57/58/59 - las mismas que antes del fix perdian ese "
            "contenido por completo (ver gaceta/tests/test_extract_tables.py)"
        ),
        province="nacion",
        has_calibrated_profile=True,
    ),
    CorpusPage(
        id="nacion-qa-segunda-tablas-1",
        pdf_path=nacion_pdf("2026-05-20-segunda.pdf"),
        section="segunda",
        from_page=64,
        to_page=66,
        content_type="mixed_tablas",
        note=(
            "2 edictos judiciales en pagina 64 + un bloque 'NUEVOS' (registro de "
            "partidos politicos) que abarca paginas 65-66 con una tabla real "
            "detectada por pymupdf en ambas - gaceta_baseline agrupa todo el bloque "
            "'NUEVOS' como un unico item (entity='NUEVOS'), lo cual es sospechoso: "
            "verificar a mano si en realidad son varios registros de partido "
            "distintos que deberian ser items separados (mismo tipo de problema que "
            "el 'NUEVOS'/'LUCIANA PONCE' visto con MinerU en fase1_findings.md, pero "
            "esta vez en el parser calibrado)"
        ),
        province="nacion",
        has_calibrated_profile=True,
    ),
    # --- random sample (seed=42), ~10 pages proportional to section size ---
    CorpusPage(
        id="nacion-qa-primera-sumario-1",
        pdf_path=nacion_pdf("2026-05-20-primera.pdf"),
        section="primera",
        from_page=1,
        to_page=1,
        content_type="sumario",
        note=(
            "Pagina de SUMARIO (indice de la edicion) - gaceta_baseline da 0 items, "
            "que deberia ser correcto (no hay entidades reales, solo un indice) - "
            "confirmar visualmente que es asi y no un falso negativo"
        ),
        province="nacion",
        has_calibrated_profile=True,
    ),
    CorpusPage(
        id="nacion-qa-primera-continuacion-1",
        pdf_path=nacion_pdf("2026-05-20-primera.pdf"),
        section="primera",
        from_page=7,
        to_page=8,
        content_type="designacion",
        note=(
            "Sample aleatorio cayo en pagina 8 sola, que resulto ser continuacion de "
            "un item (PROCEDIMIENTOS ADMINISTRATIVOS) cuyo header esta en la pagina "
            "7 - extendido a 7-8 en vez de descartarlo, para probar el caso de item "
            "multi-pagina con una muestra al azar (no curada a mano como "
            "nacion-primera-multipage-1 de PILOT_CORPUS)"
        ),
        province="nacion",
        has_calibrated_profile=True,
    ),
    CorpusPage(
        id="nacion-qa-primera-random-1",
        pdf_path=nacion_pdf("2026-05-20-primera.pdf"),
        section="primera",
        from_page=44,
        to_page=44,
        content_type="designacion",
        note="Sample aleatorio - SINDICATURA GENERAL DE LA NACION",
        province="nacion",
        has_calibrated_profile=True,
    ),
    CorpusPage(
        id="nacion-qa-segunda-random-1",
        pdf_path=nacion_pdf("2026-05-20-segunda.pdf"),
        section="segunda",
        from_page=15,
        to_page=15,
        content_type="sociedad",
        note="Sample aleatorio - avisos de constitucion de S.A.S.",
        province="nacion",
        has_calibrated_profile=True,
    ),
    CorpusPage(
        id="nacion-qa-segunda-random-2",
        pdf_path=nacion_pdf("2026-05-20-segunda.pdf"),
        section="segunda",
        from_page=19,
        to_page=19,
        content_type="sociedad",
        note="Sample aleatorio - avisos de constitucion de S.A.S.",
        province="nacion",
        has_calibrated_profile=True,
    ),
    CorpusPage(
        id="nacion-qa-segunda-random-3",
        pdf_path=nacion_pdf("2026-05-20-segunda.pdf"),
        section="segunda",
        from_page=30,
        to_page=30,
        content_type="sociedad",
        note="Sample aleatorio - avisos de constitucion de S.R.L.",
        province="nacion",
        has_calibrated_profile=True,
    ),
    CorpusPage(
        id="nacion-qa-segunda-random-4",
        pdf_path=nacion_pdf("2026-05-20-segunda.pdf"),
        section="segunda",
        from_page=33,
        to_page=33,
        content_type="convocatoria",
        note="Sample aleatorio - convocatorias a asamblea (part=CONVOCATORIAS)",
        province="nacion",
        has_calibrated_profile=True,
    ),
    CorpusPage(
        id="nacion-qa-segunda-random-5",
        pdf_path=nacion_pdf("2026-05-20-segunda.pdf"),
        section="segunda",
        from_page=37,
        to_page=37,
        content_type="sociedad",
        note="Sample aleatorio - pagina densa, 5 avisos de sociedad cortos",
        province="nacion",
        has_calibrated_profile=True,
    ),
    CorpusPage(
        id="nacion-qa-tercera-random-1",
        pdf_path=nacion_pdf("2026-05-20-tercera.pdf"),
        section="tercera",
        from_page=5,
        to_page=5,
        content_type="licitacion",
        note="Sample aleatorio - avisos de licitacion (Fuerza Aerea, Nacion Seguros)",
        province="nacion",
        has_calibrated_profile=True,
    ),
    CorpusPage(
        id="nacion-qa-tercera-random-2",
        pdf_path=nacion_pdf("2026-05-20-tercera.pdf"),
        section="tercera",
        from_page=36,
        to_page=36,
        content_type="licitacion",
        note="Sample aleatorio - avisos de licitacion (Ejercito, 2x ARCA)",
        province="nacion",
        has_calibrated_profile=True,
    ),
]
