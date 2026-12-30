"""
StyleProfiles for Boletín Oficial Provincia de Buenos Aires (GBA).

Calibrated on 2026-05-20 PDFs. Historical eras kept as named constants without
wiring (see MEMORY.md roadmap for era detection).
"""

from __future__ import annotations

import re
from datetime import date

from gaceta.parser.profile import HeaderStyle, PageMargins, StyleProfile
from gaceta.parser.types import TextSpan

from .config import Era, SectionConfig

BASE_URL = "https://boletinoficial.gba.gob.ar"
LIST_URL = "https://boletinoficial.gba.gob.ar/ediciones-anteriores"

_MARGINS = PageMargins(left=0, top=60, right=0, bottom=40)

# Unified trailer/signature pattern (Fase 3.2). Shared by oficial 2026 and
# historical constants; judicial uses the trailer-only arm (validated at 443 items).
_gba_final_line_pattern = re.compile(
    r".+\bv\.\s*\w+\.?\s*\d+\s*\Z"
    r"|^.{0,35}?\b[A-ZÁÉÍÓÚÑ][a-záéíóúñA-ZÁÉÍÓÚÑ.]+(?:\s+[A-ZÁÉÍÓÚÑ][a-záéíóúñA-ZÁÉÍÓÚÑ.]+){0,3}[.,]\s+.{2,70}?\.\s*\Z"
    r"|^\s*,\s*.{2,60}?\.\s*\Z"
    r"|^.{0,20}?\bCumplido,?\s+archivar\.\s*\Z",
    re.IGNORECASE | re.DOTALL,
)
_gba_trailer_only_pattern = re.compile(r".+\bv\.\s*\w+\.?\s*\d+\s*\Z", re.IGNORECASE)

_gba_judicial_entity_pattern = re.compile(r"^POR\s+(\d+|UN)\s+D[ÍI]AS?\s*-", re.IGNORECASE)
_gba_body_start = re.compile(r"^POR\s+(\d+|UN)\s+D[ÍI]AS?\b", re.IGNORECASE)
_gba_judicial_entity_from_body_pattern = re.compile(
    r"(?:autos(?:\s+caratulados)?|expte\.?)\s*:?\s*[“\"']([^”\"']+)[”\"']"
    r"|(?:decretado la quiebra de|quiebra de)\s+([A-ZÁÉÍÓÚÑ][^.,\n]{3,140})"
    r"|causante\s+([A-ZÁÉÍÓÚÑ][^.,\n]{3,140})"
    r"|dejados por\s+([A-ZÁÉÍÓÚÑ][^.,\n]{3,140})"
    r"|herederos y acreedores de\s+([A-ZÁÉÍÓÚÑ][^.,\n]{3,140})"
    r"|acreedores de\s+([A-ZÁÉÍÓÚÑ][^.,\n]{3,140})"
    r"|cita y emplaza a\s+([A-ZÁÉÍÓÚÑ][^.,\n]{3,140})"
    r"|cita a\s+([A-ZÁÉÍÓÚÑ][^.,\n]{3,140})"
    r"|notifica a\s+([A-ZÁÉÍÓÚÑ][^.,\n]{3,140})",
    re.IGNORECASE,
)


def _gba_colophon_filter(span: TextSpan, _page_num: int) -> bool:
    """Staff colophon on the last page of every section ("Nosotros hacemos el
    BOLETÍN OFICIAL", names, "SECRETARÍA GENERAL / Subsecretaría Legal y
    Técnica") and the cover masthead are EncodeSans under 13pt. Notice text is
    Helvetica and H2 titles are EncodeSans-Bold 18, so this never hits content.
    Without it the colophon was glued to the last item of each PDF. "VALOR DEL
    JUS >" (EncodeSans-Regular 11.2, blue) in judicial is kept on purpose.
    """
    return (
        "EncodeSans" in span.font
        and span.size < 13.0
        and not (span.color == 4043464 and abs(span.size - 11.2) < 0.1)
    )


def _gba_oficial_span_filter(span: TextSpan, _page_num: int) -> bool:
    t = span.text.strip()
    return (
        (span.color == 4276290 and span.size < 20.0)  # 29 pt: título de sección 2020
        or _gba_colophon_filter(span, _page_num)
        or (len(t) >= 16 and all(c in "0123456789abcdefABCDEF" for c in t))
        or (t == "Ver" and span.font == "Helvetica-Bold")
        or t.upper() in ("ANEXO", "ANEXOS", "ANEXO/S")
    )


# 2019-2020: el diseño vigente con otro título de sección.
_TITLES_2019 = [
    HeaderStyle(font="DINNextRoundedLTPro-Bold", size=29.2, color=5790042),
    HeaderStyle(font="DINNextRoundedLTPro-Bold", size=29.2, color=5790043),
    HeaderStyle(font="EncodeSans-Bold", size=29.2, color=4276290),
]

# ─── 2026 vigente (wired) ────────────────────────────────────────────────────

SEGUNDA = StyleProfile(  # judicial / edictos
    headers={
        2: [
            HeaderStyle(font="EncodeSans-Bold", size=18.0, color=4043464),
            HeaderStyle(font="EncodeSans-Bold", size=18.0, color=4673873),
            HeaderStyle(font="Helvetica-Bold", size=12.0, color=0),
            *_TITLES_2019,
        ],
        4: HeaderStyle(font="Helvetica-Bold", size=9.8, color=0),
    },
    page_margins=_MARGINS,
    span_filter=_gba_colophon_filter,
    entity_pattern=_gba_judicial_entity_pattern,
    final_line_pattern=_gba_trailer_only_pattern,
    entity_from_body_pattern=_gba_judicial_entity_from_body_pattern,
)

TERCERA = StyleProfile(  # jurisprudencia
    headers={
        2: HeaderStyle(font="EncodeSans-Bold", size=18.0, color=4043464),
        4: [
            HeaderStyle(font="Helvetica-Bold", size=9.0, color=0),
            # 2019: ediciones que solo traen la nómina de diarios inscriptos.
            HeaderStyle(font="DINNextRoundedLTPro-Bold", size=18.0, color=4673873),
        ],
    },
    page_margins=_MARGINS,
    span_filter=_gba_colophon_filter,
    default_section="RESOLUCIONES",
)

PRIMERA = StyleProfile(  # oficial
    headers={
        2: [HeaderStyle(font="EncodeSans-Bold", size=18.0, color=4043464), *_TITLES_2019],
        4: HeaderStyle(font="Helvetica-Bold", size=9.8, color=0),
    },
    page_margins=_MARGINS,
    span_filter=_gba_oficial_span_filter,
    # TRANSFERENCIAS, VARIOS y HONORABLE TRIBUNAL DE CUENTAS: avisos sin título.
    body_start_pattern=_gba_body_start,
    final_line_pattern=_gba_final_line_pattern,
)

# ─── Históricos (no wireados) ────────────────────────────────────────────────

# provincia/GBA 2025 — mismo diseño que oficial 2026.
PRIMERA_2025 = StyleProfile(
    headers={
        2: HeaderStyle(font="EncodeSans-Bold", size=18.0, color=4043464),
        4: HeaderStyle(font="Helvetica-Bold", size=9.8, color=0),
    },
    page_margins=_MARGINS,
    span_filter=lambda span, _: span.color == 4276290,
    final_line_pattern=_gba_final_line_pattern,
)

# provincia/GBA 2010 — diseño de época distinto.
PRIMERA_2010 = StyleProfile(
    headers={
        2: HeaderStyle(font="GillSans-Bold", size=28.0, color=0),
        4: HeaderStyle(font="HelveticaNeue-Roman", size=10.0, color=0),
    },
    page_margins=_MARGINS,
    span_filter=lambda span, _: (
        span.font == "GillSans"
        or (span.font == "GillSans-Bold" and abs(span.size - 9.0) < 0.5)
        or set(span.text.strip()) <= {"_"}
    ),
    final_line_pattern=re.compile(
        r"^.*\b[A-Z][a-zA-Z]?\.(?:[A-Z]\.)?\s*[\d.]+\s*(bis)?\.?\s*(/.*\bv\.\s*\w+\.?\s*\d+°?\S*)?\s*\Z"
        r"|^.*\bFdo\.?:?\s.*\Z",
        re.IGNORECASE | re.DOTALL,
    ),
)

# ─── 2014 a noviembre de 2018: dos y tres columnas (wired por fecha) ─────────────────────────
# Mismo esquema en todas: título de sección grande, organismo o aviso en 10 pt, y
# cada aviso cierra con el sello de la delegación ("C.C. 9.140 / sep. 3 v. sep. 16").
_INK = 2301728

_COLUMN_TITLES = [
    HeaderStyle(font="GillSans-Bold", size=28.0, color=_INK),  # 2014 - mediados de 2017
    HeaderStyle(font="GillSans-Bold", size=18.0, color=16777215),  # fines de 2017
    HeaderStyle(font="DINNextRoundedLTPro-Bold", size=24.0, color=5790043),  # 2018
]
_COLUMN_ENTITIES = [
    HeaderStyle(font="HelveticaNeue-Roman", size=10.0, color=_INK),
    HeaderStyle(font="HelveticaNeue-Roman", size=10.0, color=393988),
    HeaderStyle(font="Helvetica-Bold", size=10.0, color=_INK),
    HeaderStyle(font="Helvetica-Bold", size=10.1, color=_INK),
]
_SEAL = r"(?:[A-Z]\.\s?[A-Z]\.|[A-Z][a-z]\.)\s*\d{1,3}\.?\d{3}\b"
_seal_line = re.compile(rf"^\s*{_SEAL}\s*(?:/.*)?$")
_SECTION_NAMES = (
    "DECRETOS",
    "RESOLUCIONES",
    "RESOLUCIONES FIRMA CONJUNTA",
    "DISPOSICIONES",
    "LEYES",
    "MUNICIPALIDADES",
    "LICITACIONES",
    "VARIOS",
    "TRANSFERENCIAS",
    "CONVOCATORIAS",
    "COLEGIACIONES",
    "SOCIEDADES",
    "SOCIEDADES POR ACCIONES SIMPLIFICADAS",
    "REMATES",
    "EDICTOS",
)


def _gba_columns_filter(span: TextSpan, _page_num: int) -> bool:
    text = span.text.strip()
    if set(text) <= {"_"} or text == "Agencias":  # listado de delegaciones, no un título
        return True
    # Encabezado de página y tapa: GillSans / DINNext que no sean título de sección.
    if "GillSans" in span.font or "DINNext" in span.font:
        return not any(
            span.font == h.font and abs(span.size - h.size) < 0.1 and span.color == h.color
            for h in _COLUMN_TITLES
        )
    return False


PRIMERA_COLUMNAS = StyleProfile(
    headers={2: _COLUMN_TITLES, 4: _COLUMN_ENTITIES},
    page_margins=_MARGINS,
    span_filter=_gba_columns_filter,
    footer_pattern=_seal_line,
    known_sections=_SECTION_NAMES,
    reading_order="stream",
)
SEGUNDA_COLUMNAS = StyleProfile(
    headers={2: _COLUMN_TITLES, 4: _COLUMN_ENTITIES},
    page_margins=_MARGINS,
    span_filter=_gba_columns_filter,
    entity_pattern=_gba_judicial_entity_pattern,
    footer_pattern=_seal_line,
    entity_from_body_pattern=_gba_judicial_entity_from_body_pattern,
    default_section="EDICTOS",
    known_sections=_SECTION_NAMES,
    reading_order="stream",
)
TERCERA_COLUMNAS = StyleProfile(  # jurisprudencia: 2-7 páginas, no va al LLM
    headers={
        4: [
            HeaderStyle(font="GillSans", size=14.0, color=_INK),
            HeaderStyle(font="GillSans", size=18.0, color=_INK),
            HeaderStyle(font="GillSans-Bold", size=24.0, color=_INK),
            *_COLUMN_ENTITIES,
            HeaderStyle(font="Helvetica-Bold", size=9.0, color=_INK),
        ]
    },
    page_margins=_MARGINS,
    default_section="RESOLUCIONES",
    reading_order="stream",
)

# "sucesion" (2014-2018): una fila por causante.
#   M.P. 10 Uca. Stella M. Dominella 4-8-14 ROSA NICOLAS M.P. 35.312
_ROW_DATE = r"\b\d{1,2}[º°]?-\d{1,2}-\d{2,4}\s+"
_succession_furniture = re.compile(
    r"^(?:DEP\.|JUD\.|JUZ\.|N[º°]|SEC\.|SECRETARIO|FECHA|CAUSANTE|RECIBO|JUZGADO|DE PAZ|\s)+$"
    r"|^\W*se\s?ci\s?ta y em|^con\s?ti\s?nua\s?ción|^plazo de treinta|^úl\s?ti\s?ma pu"
    r"|^Publicación extractada|^ESTA PUBLICACIÓN",
    re.IGNORECASE,
)
SUCESION = StyleProfile(
    headers={},
    page_margins=_MARGINS,
    span_filter=lambda span, page: (
        "GillSans" in span.font
        or "DINNext" in span.font
        or bool(_succession_furniture.match(span.text.strip()))
        or _gba_columns_filter(span, page)
    ),
    entity_pattern=re.compile(rf"^POR\s+(\d+|UN)\s+D[ÍI]AS?\s*[-–]|.*{_ROW_DATE}\S", re.IGNORECASE),
    entity_from_body_pattern=re.compile(
        rf"{_ROW_DATE}([\s\S]+?)\s+{_SEAL}|{_gba_judicial_entity_from_body_pattern.pattern}",
        re.IGNORECASE,
    ),
    final_line_pattern=_seal_line,
    default_section="SUCESIONES",
    reading_order="stream",
    stream_rows=True,
)

_COLUMNS_UNTIL = date(2018, 11, 26)  # primera edición con el diseño nuevo

SECTIONS: dict[str, SectionConfig] = {
    "primera": SectionConfig(style=PRIMERA, eras=(Era(_COLUMNS_UNTIL, PRIMERA_COLUMNAS),)),
    # Edictos judiciales: gaceta.extraction.classify los rutea por ítem
    # (edicto_sucesorio / edicto_concursal / edicto_judicial).
    "segunda": SectionConfig(style=SEGUNDA, eras=(Era(_COLUMNS_UNTIL, SEGUNDA_COLUMNAS),)),
    # Jurisprudencia: classify devuelve 'skip' (sin esquema, no se paga LLM);
    # los ítems quedan en items_raw.
    "tercera": SectionConfig(style=TERCERA, eras=(Era(_COLUMNS_UNTIL, TERCERA_COLUMNAS),)),
    # Hasta 2018 los sucesorios salían en su propia sección, como tabla.
    "sucesion": SectionConfig(style=SUCESION),
    # Ediciones extra con el diseño y el contenido de la sección oficial.
    "suplemento": SectionConfig(style=PRIMERA, eras=(Era(_COLUMNS_UNTIL, PRIMERA_COLUMNAS),)),
    "suplemento_1": SectionConfig(style=PRIMERA, eras=(Era(_COLUMNS_UNTIL, PRIMERA_COLUMNAS),)),
    "suplemento_2": SectionConfig(style=PRIMERA, eras=(Era(_COLUMNS_UNTIL, PRIMERA_COLUMNAS),)),
}
