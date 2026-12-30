"""
StyleProfiles for Boletín Oficial Provincia de Córdoba.

Calibrated on 2026-05-20 PDFs. Historical eras kept as named constants without
wiring. Name mapping histórico ↔ vigente:
  - "tercera" (societario) == sociedades hoy
  - "cuarta" (licitaciones) == licitaciones hoy
  - "primera" (normativo) == legislacion hoy
"""

from __future__ import annotations

import re
from datetime import date

from gaceta.parser.profile import HeaderStyle, PageMargins, StyleProfile
from gaceta.parser.types import TextSpan

from .config import Era, SectionConfig

BASE_URL = "https://boletinoficial.cba.gov.ar"

_MARGINS = PageMargins(left=0, top=60, right=0, bottom=40)
_TEAL = 2301728

_cordoba_final_line_pattern = re.compile(r"^\d+\s+d[ií]as?\s*-\s*N[ºo°]", re.IGNORECASE)
# Fase 3.1: acotar FDO. — una firma real no supera ~150 chars; el guardrail
# global de 300 en ItemSplitter es red de seguridad adicional.
_cordoba_fdo_pattern = re.compile(r"^FDO\.?:?\s.{0,150}\Z", re.IGNORECASE | re.DOTALL)
_cordoba_legislacion_final_line_pattern = re.compile(
    r"^FDO\.?:?\s.{0,150}\Z", re.IGNORECASE | re.DOTALL
)

_cordoba_judiciales_entity_from_body_pattern = re.compile(
    r"autos\s*(?:caratulados?\s*)?:?\s*[“\"']([^”\"']+)[”\"']"
    r"|(?:decretado la quiebra de|quiebra de)\s+([A-ZÁÉÍÓÚÑ][^.,\n]{3,140})"
    r"|causante\s+([A-ZÁÉÍÓÚÑ][^.,\n]{3,140})"
    r"|dejados por\s+([A-ZÁÉÍÓÚÑ][^.,\n]{3,140})"
    r"|herederos y acreedores de\s+([A-ZÁÉÍÓÚÑ][^.,\n]{3,140})"
    r"|acreedores de\s+([A-ZÁÉÍÓÚÑ][^.,\n]{3,140})",
    re.IGNORECASE,
)


def _white_filter(span: TextSpan, page_num: int) -> bool:
    """White text (page furniture) and, on the cover, the SUMARIO index."""
    if span.color == 16777215:
        return True
    return page_num == 0 and (
        (span.font == "HelveticaLTStd-LightObl" and span.color == 19820)
        or (span.font == "HelveticaLTStd-BoldObl" and span.size < 9.0)
    )


# The cover (fecha, AÑO/TOMO, URL, SUMARIO) is detected as one table that also
# covers the first notice: it is not a table (StyleProfile.table_exclude_pattern).
_cordoba_masthead_table = re.compile(r"boletinofi\s*cial", re.IGNORECASE)


# ─── 2026 vigente (wired) ────────────────────────────────────────────────────

SOCIEDADES = StyleProfile(
    headers={
        2: HeaderStyle(font="HelveticaLTStd-BoldObl", size=12.0, color=_TEAL),
        4: HeaderStyle(font="HelveticaLTStd-Bold", size=8.0, color=_TEAL),
    },
    page_margins=_MARGINS,
    span_filter=_white_filter,
    table_exclude_pattern=_cordoba_masthead_table,
    # Cierra también los avisos sin título: FONDOS DE COMERCIO no trae ninguno.
    footer_pattern=_cordoba_final_line_pattern,
)

LEGISLACION = StyleProfile(
    headers={4: HeaderStyle(font="HelveticaLTStd-BoldObl", size=12.0, color=_TEAL)},
    page_margins=_MARGINS,
    span_filter=_white_filter,
    table_exclude_pattern=_cordoba_masthead_table,
    default_section="LEGISLACION",
    final_line_pattern=_cordoba_legislacion_final_line_pattern,
)

def _municipal_filter(span: TextSpan, page_num: int) -> bool:
    """Also drops the small "MUNICIPALIDAD DE" above each H2 name and contact data."""
    return (
        _white_filter(span, page_num)
        or (span.font == "HelveticaLTStd-BlkCond" and span.size < 19.0)
        or (span.font == "HelveticaLTStd-Obl" and span.size > 9.5)  # REDES DE CONTACTO BOE
        or (span.font == "HelveticaLTStd-LightObl" and span.size < 6.5)  # contratapa
    )


MUNICIPALIDADES = StyleProfile(
    headers={
        2: HeaderStyle(font="HelveticaLTStd-BlkCond", size=20.0, color=_TEAL),
        4: HeaderStyle(font="HelveticaLTStd-BoldObl", size=12.0, color=_TEAL),
    },
    page_margins=_MARGINS,
    span_filter=_municipal_filter,
    table_exclude_pattern=_cordoba_masthead_table,
    footer_pattern=_cordoba_final_line_pattern,  # y abre los avisos sin título
    banded=True,
)

JUDICIALES = StyleProfile(
    headers={},
    page_margins=_MARGINS,
    span_filter=_white_filter,
    table_exclude_pattern=_cordoba_masthead_table,
    default_section="JUDICIALES",
    footer_pattern=_cordoba_final_line_pattern,
    entity_from_body_pattern=_cordoba_judiciales_entity_from_body_pattern,
)

LICITACIONES = StyleProfile(
    headers={
        2: HeaderStyle(font="HelveticaLTStd-BoldObl", size=12.0, color=_TEAL),
        4: HeaderStyle(font="HelveticaLTStd-Bold", size=8.0, color=_TEAL),
    },
    page_margins=_MARGINS,
    span_filter=_white_filter,
    table_exclude_pattern=_cordoba_masthead_table,
    final_line_pattern=_cordoba_final_line_pattern,
)

# ─── Históricos (no wireados) ────────────────────────────────────────────────

# histórico "tercera" == sociedades hoy / "cuarta" == licitaciones hoy
SOCIEDADES_2025 = StyleProfile(
    headers={
        2: HeaderStyle(font="HelveticaLTStd-BoldObl", size=12.0, color=_TEAL),
        4: HeaderStyle(font="HelveticaLTStd-Bold", size=8.0, color=_TEAL),
    },
    page_margins=_MARGINS,
    span_filter=_white_filter,
    table_exclude_pattern=_cordoba_masthead_table,
    default_section="SOCIEDADES",
    final_line_pattern=_cordoba_final_line_pattern,
)
LICITACIONES_2025 = StyleProfile(
    headers={
        2: HeaderStyle(font="HelveticaLTStd-BoldObl", size=12.0, color=_TEAL),
        4: HeaderStyle(font="HelveticaLTStd-Bold", size=8.0, color=_TEAL),
    },
    page_margins=_MARGINS,
    span_filter=_white_filter,
    table_exclude_pattern=_cordoba_masthead_table,
    default_section="LICITACIONES",
    final_line_pattern=_cordoba_final_line_pattern,
)

# histórico "primera" == legislacion hoy
LEGISLACION_2025 = StyleProfile(
    headers={4: HeaderStyle(font="HelveticaLTStd-BoldObl", size=12.0, color=_TEAL)},
    page_margins=_MARGINS,
    span_filter=_white_filter,
    table_exclude_pattern=_cordoba_masthead_table,
    default_section="LEGISLACION Y NORMATIVAS",
    final_line_pattern=_cordoba_fdo_pattern,
)

_cordoba_2010_masthead = re.compile(
    r"^(C[oó]rdoba,?\s+\d{1,2}\s+de\s+\w+\s+de\s+\d{4}|A[NÑ]O\s|BOLET[IÍ]N\s+OFICIAL|E-mail:|www\.)",
    re.IGNORECASE,
)
_cordoba_2010_footer = re.compile(
    r"^\d+\s*d[ií]as?\s*[–-]\s*[\d.]+\s*[–-]\s*\d{1,2}[/-]\d{1,2}[/-]\d{2,4}",
    re.IGNORECASE,
)

# histórico "tercera" == sociedades hoy
SOCIEDADES_2010 = StyleProfile(
    headers={},
    page_margins=_MARGINS,
    span_filter=lambda span, _: (
        span.color == 16777215 or bool(_cordoba_2010_masthead.match(span.text.strip()))
    ),
    default_section="CIVILES Y COMERCIALES",
    footer_pattern=_cordoba_2010_footer,
)

# histórico "cuarta" == licitaciones hoy
LICITACIONES_2010 = StyleProfile(
    headers={},
    page_margins=_MARGINS,
    span_filter=lambda span, _: (
        span.color == 16777215 or bool(_cordoba_2010_masthead.match(span.text.strip()))
    ),
    default_section="OFICIALES Y LICITACIONES",
    footer_pattern=_cordoba_2010_footer,
)

# LEGISLACION_2010: no se porta — no viable (anexo técnico cuyos subtítulos
# comparten estilo con el header real). Ver docs/calibration-status.md.

# ─── 2014-2015: tres y cuatro columnas (wired por fecha) ──────────────────────
_COLUMN_TITLES = [
    HeaderStyle(font="Arial-Black", size=13.6, color=0),
    HeaderStyle(font="Impact", size=16.8, color=7566195),
]
# "5 días – 22662 – 22/9/2014 - $ 227,50" o, con un solo día, "N° 25455 - $ 864,60"
_columns_footer = re.compile(
    r"^\s*(?:(?:\d+|un)\s*d[ií]as?\s*[–-]\s*(?:N[º°]\s*)?[\d.]+\s*[–-]"
    r"|N[º°]\s*[\d.]+\s*[–-]\s*(?:\$|s/c))",
    re.IGNORECASE,
)
_COLUMN_MARGINS = PageMargins(left=0, top=75, right=0, bottom=40)  # encabezado en y=54-70
_columns_furniture = re.compile(
    r"^(?:VIENE DE TAPA|VIENE DE P[ÁA]G.*|CONTIN[ÚU]A EN P[ÁA]G.*"
    r"|Bolet[íi]n Oficial de la Provincia de C[óo]rdoba.*"
    r"|CONSULTE NUESTRA P[ÁA]GINA WEB.*|Consultas a los? e-?mails?.*"
    r"|(?:https?://|www\.)boletinoficial\S*|boletinoficial\S*@\S+|E-mail: boe@\S+)$",
    re.IGNORECASE,
)


def _columns_filter(span: TextSpan, _page_num: int) -> bool:
    return span.color == 16777215 or bool(_columns_furniture.match(span.text.strip()))


def _columns(default_section: str, *, judicial: bool = False) -> StyleProfile:
    return StyleProfile(
        headers={2: _COLUMN_TITLES},
        page_margins=_COLUMN_MARGINS,
        span_filter=_columns_filter,
        default_section=default_section,
        footer_pattern=_columns_footer,
        entity_from_body_pattern=(
            _cordoba_judiciales_entity_from_body_pattern if judicial else None
        ),
        reading_order="stream",
    )


JUDICIALES_COLUMNAS = _columns("JUDICIALES", judicial=True)
SOCIEDADES_COLUMNAS = _columns("SOCIEDADES")
LICITACIONES_COLUMNAS = _columns("LICITACIONES")
def _legislation_filter(span: TextSpan, page_num: int) -> bool:
    """Ministry names are drawn in the middle of an act's text and would cut it."""
    return _columns_filter(span, page_num) or any(
        span.font == t.font and abs(span.size - t.size) < 0.1 for t in _COLUMN_TITLES
    )


LEGISLACION_COLUMNAS = StyleProfile(
    headers={
        4: [
            HeaderStyle(font="TimesNewRomanPS-BoldItalicMT", size=12.0, color=0),
            HeaderStyle(font="TimesNewRomanPS-ItalicMT", size=12.0, color=0),
        ],
    },
    page_margins=_COLUMN_MARGINS,
    span_filter=_legislation_filter,
    default_section="LEGISLACION",
    final_line_pattern=_cordoba_legislacion_final_line_pattern,
    reading_order="stream",
)
_COLUMNS_UNTIL = date(2016, 1, 5)  # primera edición con el diseño nuevo

SECTIONS: dict[str, SectionConfig] = {
    "legislacion": SectionConfig(
        style=LEGISLACION, eras=(Era(_COLUMNS_UNTIL, LEGISLACION_COLUMNAS),)
    ),
    "judiciales": SectionConfig(style=JUDICIALES, eras=(Era(_COLUMNS_UNTIL, JUDICIALES_COLUMNAS),)),
    "sociedades": SectionConfig(style=SOCIEDADES, eras=(Era(_COLUMNS_UNTIL, SOCIEDADES_COLUMNAS),)),
    "licitaciones": SectionConfig(
        style=LICITACIONES, eras=(Era(_COLUMNS_UNTIL, LICITACIONES_COLUMNAS),)
    ),
    "municipalidades": SectionConfig(style=MUNICIPALIDADES),
}
