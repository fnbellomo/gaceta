"""Corpus of hand-picked pages from real Boletin Oficial PDFs already in the repo.

Page numbers are 0-indexed (PyMuPDF convention), matching `Item.from_page`/`to_page`
in gaceta.parser.schemas. Ranges are inclusive on both ends.

PILOT_CORPUS (Fase 0/1): Nacion only, where gaceta_baseline has a calibrated
StyleProfile - covers designaciones, sociedades, licitaciones plus a multi-page item.

FASE2_CORPUS: GBA/CABA/Cordoba/Neuquen (no StyleProfile calibrated at all - see
gaceta/sources/{gba,caba,cordoba,neuquen}.py, all profiles are None) plus historical
Nacion PDFs (2000, 2010) - confirmed empirically that today's calibrated Nacion
profile produces 0 items on either (font signatures changed over the years). So for
every FASE2_CORPUS page, has_calibrated_profile=False: gaceta_baseline cannot run,
which is itself the central finding motivating this whole evaluation.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

# gaceta/eval/pdf2md_eval/corpus.py -> 3 .parent reaches gaceta/ (not the repo
# root anymore, since eval/ moved inside gaceta/ - see MEMORY.md for the reorg).
GACETA_ROOT = Path(__file__).parent.parent.parent
# Small curated set, versioned permanently (unlike gaceta/data/, which is the
# gitignored operational scrape cache - see MEMORY.md).
FIXTURES_ROOT = GACETA_ROOT / "tests" / "fixtures"


def nacion_pdf(name: str) -> Path:
    return FIXTURES_ROOT / "nacion" / name


def gba_pdf(name: str) -> Path:
    return FIXTURES_ROOT / "gba" / name


def caba_pdf(name: str) -> Path:
    return FIXTURES_ROOT / "caba" / name


def cordoba_pdf(name: str) -> Path:
    return FIXTURES_ROOT / "cordoba" / name


def neuquen_pdf(name: str) -> Path:
    return FIXTURES_ROOT / "neuquen" / name


@dataclass(frozen=True)
class CorpusPage:
    id: str
    pdf_path: Path
    section: str  # primera | segunda | tercera | completo | ... (province-specific)
    from_page: int
    to_page: int
    content_type: str
    note: str
    province: str = "nacion"
    has_calibrated_profile: bool = True


PILOT_CORPUS: list[CorpusPage] = [
    CorpusPage(
        id="nacion-primera-designacion-1",
        pdf_path=nacion_pdf("2026-05-20-primera.pdf"),
        section="primera",
        from_page=3,
        to_page=3,
        content_type="designacion",
        note="Decreto 368/2026 - Designa Subsecretario de Coordinacion Administrativa (single page)",
    ),
    CorpusPage(
        id="nacion-primera-multipage-1",
        pdf_path=nacion_pdf("2026-05-20-primera.pdf"),
        section="primera",
        from_page=9,
        to_page=11,
        content_type="designacion",
        note="Resolucion 78/2026 AABE, spans 3 pages - tests cross-page continuation",
    ),
    CorpusPage(
        id="nacion-segunda-sociedad-1",
        pdf_path=nacion_pdf("2026-05-20-segunda.pdf"),
        section="segunda",
        from_page=2,
        to_page=3,
        content_type="sociedad",
        note="AHNON S.A. - constitucion de sociedad con datos de socios (persona->empresa)",
    ),
    CorpusPage(
        id="nacion-segunda-partido-1",
        pdf_path=nacion_pdf("2026-05-20-segunda.pdf"),
        section="segunda",
        from_page=69,
        to_page=70,
        content_type="partido_politico",
        note="NUEVOS LUCIANA PONCE - LA IZQUIERDA DE LOS TRABAJADORES",
    ),
    CorpusPage(
        id="nacion-tercera-adjudicaciones-1",
        pdf_path=nacion_pdf("2026-05-20-tercera.pdf"),
        section="tercera",
        from_page=33,
        to_page=33,
        content_type="licitacion",
        note="Pagina con multiples adjudicaciones, datos clave-valor (OBJETO/ADJUDICATARIO/IMPORTE)",
    ),
    CorpusPage(
        id="nacion-tercera-dictamen-1",
        pdf_path=nacion_pdf("2026-05-20-tercera.pdf"),
        section="tercera",
        from_page=35,
        to_page=35,
        content_type="licitacion",
        note="Dictamenes de evaluacion con montos adjudicados en texto",
    ),
]

FASE2_CORPUS: list[CorpusPage] = [
    CorpusPage(
        id="gba-oficial-redeterminacion-1",
        pdf_path=gba_pdf("2026-05-20-oficial.pdf"),
        section="oficial",
        from_page=2,
        to_page=2,
        content_type="licitacion",
        note=(
            "Resolucion 316-MIYSPGP-2026, redeterminacion de precios de obra publica "
            "(Ley 15.557) - single-column, self-contained on one page"
        ),
        province="gba",
        has_calibrated_profile=False,
    ),
    CorpusPage(
        id="gba-oficial-redeterminacion-2",
        pdf_path=gba_pdf("2026-05-20-oficial.pdf"),
        section="oficial",
        from_page=3,
        to_page=3,
        content_type="licitacion",
        note=(
            "Resolucion 126-SSRHMIYSPGP-2026, incluye una tabla real de referencias "
            "ANEXO/S (IF-... + hash + link) antes del cuerpo del texto"
        ),
        province="gba",
        has_calibrated_profile=False,
    ),
    CorpusPage(
        id="caba-completo-regularizacion-1",
        pdf_path=caba_pdf("2026-05-20-completo.pdf"),
        section="completo",
        from_page=50,
        to_page=50,
        content_type="procedimiento_administrativo",
        note=(
            "Pagina de un expediente de regularizacion de obras (DGROC) - fragmento "
            "de un item multi-pagina, single-column, denso"
        ),
        province="caba",
        has_calibrated_profile=False,
    ),
    CorpusPage(
        id="cordoba-sociedades-asambleas-1",
        pdf_path=cordoba_pdf("2026-05-20-sociedades.pdf"),
        section="sociedades",
        from_page=5,
        to_page=5,
        content_type="sociedad",
        note=(
            "Layout a 3 columnas con 6+ avisos de asamblea cortos en la misma pagina "
            "(clubes, asociaciones civiles, S.A.) - el peor caso de reading-order "
            "identificado en Fase 0/1, ahora en un layout todavia mas dificil"
        ),
        province="cordoba",
        has_calibrated_profile=False,
    ),
    CorpusPage(
        id="neuquen-completo-concurso-1",
        pdf_path=neuquen_pdf("2026-05-19-completo.pdf"),
        section="completo",
        from_page=3,
        to_page=3,
        content_type="concurso_personal",
        note="Requisitos de concurso para vacantes tecnicas/profesionales, single-column",
        province="neuquen",
        has_calibrated_profile=False,
    ),
    CorpusPage(
        id="nacion-historico-2000-tablas-1",
        pdf_path=nacion_pdf("2000-01-03_seccion_primera.pdf"),
        section="primera",
        from_page=2,
        to_page=2,
        content_type="tabla_formulario",
        note=(
            "Formulario ANEXO I con tablas reales (grilla F/M/TOTAL por grupo etario) "
            "de un boletin de hace 26 anios - formato totalmente distinto al actual "
            "(font signatures no coinciden, gaceta_baseline da 0 items)"
        ),
        province="nacion",
        has_calibrated_profile=False,
    ),
    CorpusPage(
        id="nacion-historico-2010-designaciones-1",
        pdf_path=nacion_pdf("2010-01-04-seccion_primera.pdf"),
        section="primera",
        from_page=2,
        to_page=2,
        content_type="designacion",
        note=(
            "Layout real a 2 columnas con multiples decretos de designacion/renuncia "
            "y una tabla real de personal (ANEXO I: apellido/DNI/funcion/nivel/grado) "
            "- el caso mas representativo del objetivo del proyecto (persona->cargo)"
        ),
        province="nacion",
        has_calibrated_profile=False,
    ),
    # --- corpus expansion (plan Paso 5) ---
    CorpusPage(
        id="gba-judicial-citacion-1",
        pdf_path=gba_pdf("2026-05-20-judicial.pdf"),
        section="judicial",
        from_page=4,
        to_page=4,
        content_type="edicto_judicial",
        note=(
            "Pagina densa de edictos judiciales (citaciones/emplazamientos) - eje de "
            "riesgo GBA judicial senalado en el plan original del harness; multi-item "
            "single-column"
        ),
        province="gba",
        has_calibrated_profile=False,
    ),
    CorpusPage(
        id="cordoba-judiciales-concurso-1",
        pdf_path=cordoba_pdf("2026-05-20-judiciales.pdf"),
        section="judiciales",
        from_page=3,
        to_page=3,
        content_type="edicto_judicial",
        note=(
            "Avisos judiciales Cordoba (concursos preventivos / citaciones). Sustituye "
            "a licitaciones.pdf que en disco es un PDF vacio (0 pages, 320KB) - ver "
            "nota en fase2_findings.md"
        ),
        province="cordoba",
        has_calibrated_profile=False,
    ),
    CorpusPage(
        id="cordoba-judiciales-sucesion-1",
        pdf_path=cordoba_pdf("2026-05-20-judiciales.pdf"),
        section="judiciales",
        from_page=10,
        to_page=10,
        content_type="edicto_judicial",
        note=(
            "Segunda pagina Cordoba judiciales (sucesiones / emplazamientos a "
            "herederos) - layout multi-aviso tipico de la seccion"
        ),
        province="cordoba",
        has_calibrated_profile=False,
    ),
    CorpusPage(
        id="gba-primera-personal-1",
        pdf_path=gba_pdf("2026-05-20-primera.pdf"),
        section="primera",
        from_page=16,
        to_page=16,
        content_type="designacion",
        note=(
            "Reubicacion de personal + bonificacion por titulo (agente Elvira Aurora "
            "GUERRA) - eje paralelo a designacion de PILOT_CORPUS en otra provincia"
        ),
        province="gba",
        has_calibrated_profile=False,
    ),
]
