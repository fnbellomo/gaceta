"""
StyleProfiles and URLs for Boletin Oficial Nacion (2025 format).

Font/size/color values discovered via scripts/inspect_nacion.py on:
  - 2025-06-13-seccion-segunda.pdf
  - 2025-09-16-seccion-segunda.pdf
  - 2025-06-13-seccion-tercera.pdf
  - 2025-09-16-seccion-tercera.pdf

PRIMERA profile: based on the same design system as Segunda/Tercera. Run
inspect_styles() on a sample primera.pdf to verify/adjust header sizes.
"""

import re
from datetime import date
from pathlib import Path

import pymupdf

from gaceta.parser.profile import HeaderStyle, PageMargins, StyleProfile
from gaceta.parser.types import TextSpan

from .config import Era, SectionConfig

BASE_URL = "https://www.boletinoficial.gob.ar"

_BLUE = 35279  # #0089cf
_LIGHT_BG = 15987700  # #f3f3f4
_WATERMARK = 16777215  # #ffffff

# Subsection boilerplate labels ("Avisos Nuevos" / "Avisos Anteriores") styled with
# the same font/size/color as real H4 entity names. _merge.py's vertical merge glues
# them onto the following entity name ("NUEVOS ACTIVE CONSULTING S.A."), see
# eval/pdf2md_eval/results/fase_nacion_qa.md. Previously they were dropped with
# span_filter, but when the label is the ONLY heading of a block (e.g. the
# "NUEVOS" partidos-politicos block, segunda 2026-05-20 pp. 65-66) that left the
# block without entity and the splitter discarded it (content loss; QA 11/12).
# Now the label is only stripped as a prefix of a multi-line merged H4 span
# (StyleProfile.entity_label_prefix_pattern); a bare label stays as entity.
_LABEL_PREFIX_PATTERN = re.compile(r"^(?:NUEVOS|ANTERIORES)\s+")

PRIMERA = StyleProfile(
    headers={
        2: HeaderStyle(font="HelveticaNeueLTStd-BdCn", size=28.0, color=_BLUE),
        3: HeaderStyle(font="HelveticaNeueLTStd-BdCn", size=14.0, color=_BLUE),
        4: HeaderStyle(font="HelveticaNeueLTStd-Bd", size=14.0, color=0),
    },
    page_margins=PageMargins(top=45, bottom=40),
    span_filter=lambda span, _: span.color in {_LIGHT_BG, _WATERMARK},
    entity_label_prefix_pattern=_LABEL_PREFIX_PATTERN,
    h3_as_h2_patterns=["MINISTERIO", "JEFATURA DE GABINETE", "PODER EJECUTIVO"],
)

SEGUNDA = StyleProfile(
    headers={
        2: HeaderStyle(font="HelveticaNeueLTStd-BdCn", size=28.0, color=_BLUE),
        3: HeaderStyle(font="HelveticaNeueLTStd-BdCn", size=14.0, color=_BLUE),
        4: HeaderStyle(font="HelveticaNeueLTStd-Bd", size=14.0, color=0),
    },
    page_margins=PageMargins(top=45, bottom=40),
    span_filter=lambda span, _: span.color in {_LIGHT_BG, _WATERMARK},
    entity_label_prefix_pattern=_LABEL_PREFIX_PATTERN,
    h3_as_h2_patterns=[],
)

TERCERA = StyleProfile(
    headers={
        2: HeaderStyle(font="HelveticaNeueLTStd-BdCn", size=26.0, color=_BLUE),
        3: HeaderStyle(font="HelveticaNeueLTStd-BdCn", size=14.0, color=_BLUE),
        4: [
            HeaderStyle(font="HelveticaNeueLTStd-Bd", size=14.0, color=0),
            # 2026-11-27 (edición clasificada por rubro, "SUMINISTROS"/"OBRAS"):
            # el mismo Bd 14 del organismo sale en teal 2301728 en vez de negro.
            # Ese color no aparece en el fixture QA 2026-05-20 ni en el resto de
            # la semana 2026-11-24/30, así que no mueve el QA 12/12.
            HeaderStyle(font="HelveticaNeueLTStd-Bd", size=14.0, color=2301728),
        ],
    },
    page_margins=PageMargins(top=45, bottom=40),
    span_filter=lambda span, _: span.color in {_LIGHT_BG, _WATERMARK},
    entity_label_prefix_pattern=_LABEL_PREFIX_PATTERN,
    h3_as_h2_patterns=["PREADJUDICACIONES", "ADJUDICACIONES", "DICTÁMENES DE EVALUACIÓN"],
)

# ─── Históricos (no wireados — ver MEMORY.md roadmap de backfill) ─────────────
# Portados como constantes históricas. Fase 2 deliberately does NOT select StyleProfile
# by date; these constants preserve validated calibration until era detection lands.
#
# Reconciliación 2026-07-26 (inspect_styles sobre 2026-05-20): el lab mapea la
# jerarquía tipográfica distinto a prod (ej. SEGUNDA lab H2=BdCn/24/negro vs prod
# H2=BdCn/28/azul). Prod tiene QA 12/12 independiente — NO se reemplazó. Los
# configs "2026" del lab quedan como referencia histórica abajo cuando aportan
# mecanismos (listas de estilos, entity_exclude) útiles para backfill.

SEGUNDA_2010 = StyleProfile(
    headers={
        2: HeaderStyle(font="HelveticaLTStd-Bold", size=10.0, color=0),
        4: [
            HeaderStyle(font="Helvetica-Bold", size=8.5, color=0),
            HeaderStyle(font="HelveticaLTStd-Bold", size=8.5, color=0),
        ],
    },
    page_margins=PageMargins(top=45, bottom=40),
    span_filter=lambda span, _: (
        span.color == _WATERMARK
        or span.font in (
            "HelveticaNeueLTStd-LtCn", "BodoniStd-Bold", "BodoniStd-Book",
            "HelveticaNeueLTStd-BdCn",
        )
        or (span.font == "HelveticaLTStd-Bold" and abs(span.size - 10.5) < 0.1)
    ),
    default_section="CONTRATOS SOBRE PERSONAS JURIDICAS",
)

TERCERA_2010 = StyleProfile(
    headers={
        2: HeaderStyle(font="BodoniStd", size=26.0, color=0),
        3: HeaderStyle(font="HelveticaLTStd-BoldObl", size=8.0, color=0),
        4: HeaderStyle(font="HelveticaLTStd-Bold", size=8.0, color=0),
    },
    page_margins=PageMargins(top=45, bottom=40),
    span_filter=lambda span, _: (
        span.color == _WATERMARK
        or span.font in (
            "HelveticaNeueLTStd-LtCn", "BodoniStd-Bold", "BodoniStd-Book",
            "HelveticaNeueLTStd-BdCn", "HelveticaNeueLTStd-Cn",
        )
    ),
    default_section="TERCERA SECCION",
    entity_exclude_pattern=re.compile(r"^OBJETO\b", re.IGNORECASE),
)

PRIMERA_2010 = StyleProfile(
    headers={
        2: [
            HeaderStyle(font="BodoniStd-BoldCondensed", size=14.0, color=0),
            HeaderStyle(font="BodoniStd-BoldCondensed", size=22.5, color=0),
        ],
        4: [
            HeaderStyle(font="Helvetica-Bold", size=8.5, color=0),
            HeaderStyle(font="Helvetica-Bold", size=10.5, color=0),
        ],
    },
    page_margins=PageMargins(top=45, bottom=40),
    span_filter=lambda span, _: (
        span.color == _WATERMARK
        or span.font in (
            "HelveticaNeueLTStd-LtCn", "BodoniStd-Bold", "BodoniStd-Book",
            "HelveticaNeueLTStd-BdCn", "HelveticaNeueLTStd-Cn", "HelveticaNeue-Condensed",
        )
    ),
    default_section="PRIMERA SECCION",
    entity_exclude_pattern=re.compile(
        r"^Art(?:\.|[íi]?culo)?\s*\d+|^ANEXO|^CAP[IÍ]TULO", re.IGNORECASE
    ),
    final_line_pattern=re.compile(
        r".*[—-]\s*[A-ZÁÉÍÓÚÑ][\wÁÉÍÓÚÑáéíóúñ.]*(\s+[A-ZÁÉÍÓÚÑ]?[\wÁÉÍÓÚÑáéíóúñ.]*)*\.?\s*(#F\d+F#)?\s*\Z"
        r"|^e\.\s*\d{1,2}/\d{1,2}(?:/\d{2,4})?\s*N[ºo°]\s*[\d./]+\s*v\.\s*\d{1,2}/\d{1,2}/\d{2,4}\s*\Z",
        re.IGNORECASE,
    ),
)

SEGUNDA_2000 = StyleProfile(
    headers={4: HeaderStyle(font="Helvetica-Bold", size=8.5, color=2301728)},
    page_margins=PageMargins(top=45, bottom=40),
    span_filter=lambda span, _: (
        (span.font == "Helvetica" and abs(span.size - 10.5) < 0.1)
        or (span.font == "Helvetica-Bold" and abs(span.size - 16.0) < 0.1)
        or (span.font == "Helvetica-Bold" and abs(span.size - 12.0) < 0.1)
        or (len(span.text.strip()) == 3 and span.text.strip()[0] in "\"'“")
    ),
    default_section="SEGUNDA SECCION",
    final_line_pattern=re.compile(
        r"^[A-ZÁÉÍÓÚÑ][^\n]{2,70}\sN[ºo°]\s*[\d.]+\s*\Z"
        r"|^[A-ZÁÉÍÓÚÑ][^\n]{2,70}\se\.\s*\d+/\d+\s*N[ºo°]\s*[\d.]+\s*v\.\s*\d+/\d+(/\d+)?\s*\Z",
        re.IGNORECASE,
    ),
)

TERCERA_2000 = StyleProfile(
    headers={
        4: [
            HeaderStyle(font="Helvetica-Bold", size=8.5, color=0),
            HeaderStyle(font="Helvetica-Bold", size=10.5, color=0),
        ],
    },
    page_margins=PageMargins(top=45, bottom=40),
    span_filter=lambda span, _: (
        (span.font == "Helvetica" and abs(span.size - 10.0) < 0.1)
        or (span.font == "Helvetica-Bold" and abs(span.size - 12.0) < 0.1)
    ),
    default_section="TERCERA SECCION",
    entity_exclude_pattern=re.compile(r"^OBJETO\b", re.IGNORECASE),
)

PRIMERA_2000 = StyleProfile(
    headers={
        4: [
            HeaderStyle(font="Helvetica-Bold", size=8.5, color=2301728),
            HeaderStyle(font="Helvetica-Bold", size=8.2, color=2301728),
        ],
    },
    page_margins=PageMargins(top=45, bottom=40),
    span_filter=lambda span, _: (
        (span.font == "Helvetica" and abs(span.size - 10.5) < 0.1)
        or (span.font == "Helvetica-Bold" and abs(span.size - 16.0) < 0.1)
        or (span.font == "Helvetica-Bold" and abs(span.size - 12.0) < 0.1)
        or (span.font == "Helvetica-Bold" and abs(span.size - 10.0) < 0.1)
    ),
    default_section="PRIMERA SECCION",
    entity_exclude_pattern=re.compile(
        r"^Art(?:\.|[íi]?culo)?\s*\d+|^ANEXO|^CAP[IÍ]TULO", re.IGNORECASE
    ),
    final_line_pattern=re.compile(
        r".*[—-]\s*[A-ZÁÉÍÓÚÑ][\wÁÉÍÓÚÑáéíóúñ.]*(\s+[A-ZÁÉÍÓÚÑ]?[\wÁÉÍÓÚÑáéíóúñ.]*)*\.?\s*(#F\d+F#)?\s*\Z"
        r"|^e\.\s*\d{1,2}/\d{1,2}(?:/\d{2,4})?\s*N[ºo°]\s*[\d./]+\s*v\.\s*\d{1,2}/\d{1,2}/\d{2,4}\s*\Z",
        re.IGNORECASE,
    ),
)

# ─── 2010-2025: corte por marcadores ─────────────────────────────────────────
# Cada aviso va entre marcadores invisibles (#I4664106I# ... #F4664106F#) en las
# tres secciones, de 2010 a hoy. Con ellos el corte no depende de la tipografía:
# los estilos de abajo solo dan el nombre de la sección, y se listan los de todas
# las épocas juntas porque no chocan entre sí. Los marcadores sirven además de
# conteo exacto para validar. Ver docs/backfill-smoke.md.
_NOTICE_OPEN = re.compile(r"#\s*I\s*\d+\s*I\s*#")
_NOTICE_CLOSE = re.compile(r"#\s*F\s*\d+\s*F\s*#")
_INK = 2301728

_WHITE_TITLES = [
    HeaderStyle(font="HelveticaNeueLTStd-Bd", size=size, color=_WATERMARK)
    for size in (13.9, 14.0, 14.3, 15.8, 16.0, 17.0, 17.8, 18.0)
]
_HISTORIC_PRIMERA_TITLES = [
    HeaderStyle(font="BodoniStd-BoldCondensed", size=22.5, color=_INK),
    HeaderStyle(font="BodoniStd-BoldCondensed", size=17.0, color=_INK),
    *_WHITE_TITLES,
]
_HISTORIC_SEGUNDA_TITLES = [
    HeaderStyle(font="BodoniStd-Bold", size=16.0, color=_INK),
    HeaderStyle(font="HelveticaLTStd-Bold", size=10.0, color=_INK),
    HeaderStyle(font="HelveticaNeueLTStd-Bd", size=14.0, color=_INK),
    HeaderStyle(font="HelveticaNeueLTStd-Bd", size=14.0, color=0),
    *_WHITE_TITLES,
]
_HISTORIC_TERCERA_TITLES = [
    HeaderStyle(font="BodoniStd", size=26.0, color=_INK),
    HeaderStyle(font="HelveticaNeueLTStd-Bd", size=22.0, color=_INK),
    HeaderStyle(font="HelveticaNeueLTStd-BdIt", size=8.5, color=_INK),
    HeaderStyle(font="HelveticaNeueLTStd-Bd", size=14.0, color=_INK),
    HeaderStyle(font="HelveticaNeueLTStd-Bd", size=14.0, color=0),
    *_WHITE_TITLES,
]
_RUNNING_HEADER = re.compile(
    r"\s*(?:\d{1,3}|-?\s*(?:Primera|Segunda|Tercera) Secci[oó]n"
    r"|BOLET[IÍ]N OFICIAL N[º°].*|(?:Lunes|Martes|Mi[eé]rcoles|Jueves|Viernes|S[aá]bado)"
    r" \d{1,2} de \w+ de \d{4})\s*",
    re.IGNORECASE,
)
# Lo que sigue al organismo en negrita (número de acto, objeto) va al cuerpo.
_AFTER_ENTITY = re.compile(
    r"^(?:Decreto|Decisi[oó]n|Resoluci[oó]n|Disposici[oó]n|Ley|Acordada|Comunicaci[oó]n|Circular"
    r"|Licitaci[oó]n|Contrataci[oó]n|Concurso|Subasta|Compulsa|Adjudicaci[oó]n|Expediente|Objeto"
    r"|Art(?:\.|[íi]culo)?\s*\d+)\b",
    re.IGNORECASE,
)


# Letra del índice alfabético de sociedades: “A”, “B”...
_INDEX_LETTER = re.compile(r"\s*[“\"]?[A-ZÑ][”\"]?\s*")


def _historic_filter(span: TextSpan, _page_num: int) -> bool:
    if span.color == _WATERMARK:  # índices ocultos; los títulos sobre fondo azul se quedan
        return not any(
            span.font == h.font and abs(span.size - h.size) < 0.1 for h in _WHITE_TITLES
        )
    if "Roman" in span.font:
        return False
    return bool(_RUNNING_HEADER.fullmatch(span.text) or _INDEX_LETTER.fullmatch(span.text))


def _bold(size: float, color: int) -> HeaderStyle:
    return HeaderStyle(font="HelveticaNeueLTStd-Bd", size=size, color=color)


_SEAL_LINE = re.compile(r"^e\.\s*\d{2}/\d{2}/\d{4}\s+N[º°]")


def _historic(
    titles: list[HeaderStyle],
    default_section: str,
    *,
    labels: list[HeaderStyle] | None = None,
    tables: bool,
) -> StyleProfile:
    """`labels`: "NUEVOS" / "ANTERIORES", que van a subpart."""
    return StyleProfile(
        headers={2: titles, 3: labels or []},
        page_margins=PageMargins(top=45, bottom=0),
        span_filter=_historic_filter,
        default_section=default_section,
        entity_exclude_pattern=_AFTER_ENTITY,
        reading_order="stream",
        stream_tables=tables,
        notice_open_pattern=_NOTICE_OPEN,
        notice_close_pattern=_NOTICE_CLOSE,
        known_sections=_SECTION_NAMES,
        # Sucesorios: una tabla de causantes por juzgado, sin marcadores.
        unmarked_sections=("SUCESIONES",),
        footer_pattern=_SEAL_LINE,
    )


# Nombres tal como salen del perfil vigente: rules.classify los usa.
_SECTION_NAMES = (
    "SOCIEDADES ANÓNIMAS",
    "SOCIEDADES POR ACCIÓN SIMPLIFICADA",
    "SOCIEDADES DE RESPONSABILIDAD LIMITADA",
    "OTRAS SOCIEDADES",
    "CONVOCATORIAS",
    "TRANSFERENCIAS DE FONDO DE COMERCIO",
    "AVISOS COMERCIALES",
    "REMATES COMERCIALES",
    "BALANCES",
    "CITACIONES Y NOTIFICACIONES. CONCURSOS Y QUIEBRAS. OTROS",
    "SUCESIONES",
    "REMATES JUDICIALES",
    "PARTIDOS POLÍTICOS",
)

# 2-4 columnas, sin tablas: find_tables() toma las columnas por celdas.
PRIMERA_COLUMNAS = _historic(_HISTORIC_PRIMERA_TITLES, "PRIMERA SECCION", tables=False)
SEGUNDA_COLUMNAS = _historic(
    # Bd 12 negro: solo 2017 ("Sociedades Anónimas"); en una columna es "NUEVOS".
    [*_HISTORIC_SEGUNDA_TITLES, _bold(12.0, 0)],
    "SEGUNDA SECCION",
    labels=[_bold(10.0, _INK), _bold(10.0, 0)],
    tables=False,
)
TERCERA_COLUMNAS = _historic(
    [*_HISTORIC_TERCERA_TITLES, _bold(12.0, 0)], "TERCERA SECCION", tables=False
)
# Una columna.
PRIMERA_2018 = _historic(_HISTORIC_PRIMERA_TITLES, "PRIMERA SECCION", tables=True)
SEGUNDA_2018 = _historic(
    _HISTORIC_SEGUNDA_TITLES, "SEGUNDA SECCION", labels=[_bold(12.0, 0)], tables=True
)
TERCERA_2018 = _historic(_HISTORIC_TERCERA_TITLES, "TERCERA SECCION", tables=True)

_ONE_COLUMN_FROM = date(2017, 6, 1)  # primera edición con el diseño nuevo
# El diseño vigente empezó entre el 2024-04-09 y el 2025-04-08 (sin fecha exacta): en ese
# tramo decide la cabecera del PDF. Con el perfil equivocado el conteo da bien igual, por
# los marcadores, pero `part` sale mal y rules.classify descarta sociedades.
_CURRENT_FROM = date(2025, 4, 8)
_CURRENT_MASTHEAD_COLOR = 44783


def _has_old_masthead(pdf: Path) -> bool:
    with pymupdf.open(pdf) as doc:
        return not any(
            span["color"] == _CURRENT_MASTHEAD_COLOR and span["size"] > 30
            for block in doc[0].get_text("dict")["blocks"]
            for line in block.get("lines", [])
            for span in line["spans"]
        )


def _section(columns: StyleProfile, one_column: StyleProfile, current: StyleProfile) -> SectionConfig:
    return SectionConfig(
        style=current, eras=(Era(_ONE_COLUMN_FROM, columns), Era(_CURRENT_FROM, one_column, _has_old_masthead))
    )


SECTIONS: dict[str, SectionConfig] = {
    "primera": _section(PRIMERA_COLUMNAS, PRIMERA_2018, PRIMERA),
    "segunda": _section(SEGUNDA_COLUMNAS, SEGUNDA_2018, SEGUNDA),
    "tercera": _section(TERCERA_COLUMNAS, TERCERA_2018, TERCERA),
}
