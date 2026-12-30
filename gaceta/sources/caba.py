"""
StyleProfiles for Boletín Oficial CABA.

CABA publishes one physical PDF per day containing 6 logical sub-documents
by page range. Page count varies a lot day to day (497-812+ pages observed
across one week), so each SectionConfig's page_range is computed per-PDF by
`_detect_ranges` (content-based, see docstring below) rather than pinned to
one edition's page numbers. See docs/calibration-status.md.

LLM extraction runs for every section via gaceta.extraction (routing per item).
"""

from __future__ import annotations

import logging
import re
import unicodedata
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path

import pymupdf

from gaceta.parser.profile import HeaderStyle, PageMargins, StyleProfile

from .config import SectionConfig

log = logging.getLogger(__name__)

BASE_URL = "https://documentosboletinoficial.buenosaires.gob.ar/publico"

_MARGINS = PageMargins(left=0, top=55, right=0, bottom=45)


def _caba_span_filter(span, _page_num: int) -> bool:
    return span.color == 16777215 or span.font in ("Helvetica", "Times-Roman")


_caba_entity_pattern = re.compile(
    r"^(DECRETO|RESOLUCI[OÓ]N|DISPOSICI[OÓ]N)(?:\s+\w+){0,3}\s+N\.?\s*[°º]\s*\d+",
    re.IGNORECASE,
)
_caba_final_line_pattern = re.compile(
    r"^[A-ZÁÉÍÓÚÑ][\wÁÉÍÓÚÑáéíóúñ.]*(\s+[A-ZÁÉÍÓÚÑ][\wÁÉÍÓÚÑáéíóúñ.]*)*"
    r"(\s*-\s*[A-ZÁÉÍÓÚÑ][\wÁÉÍÓÚÑáéíóúñ.]*(\s+[A-ZÁÉÍÓÚÑ][\wÁÉÍÓÚÑáéíóúñ.]*)*)*\Z"
)
_caba_vence_footer_pattern = re.compile(r"^Vence:?\s*\d", re.IGNORECASE)
_caba_third_line_entity_pattern = re.compile(r"^(?:[^\n]*\n){2}([^\n]+)")
# Trimestrales: each notice opens with white-on-color Helvetica-Bold 16 titles
# (section "Trimestrales", kind "Trimestral de contratos s/Ley de Presupuesto" or
# "Rectificación", then the organism, e.g. "Vicejefatura de Gobierno"). The
# generic CABA filter drops all white text, and the old entity_pattern
# ("^Trimestral N") never matched the body line ("Trimestre N.° 3/26"), so the
# section gave 0 items on every live 2026-11 edition. Keep the organism title as
# H4 entity; drop the kind/section labels.
_TRIMESTRAL_LABEL_RE = re.compile(
    r"^(?:Trimestrales?|Trimestral\s+de\s+contratos\b.*|Rectificaci[oó]n)\s*$",
    re.IGNORECASE,
)
_TRIMESTRAL_TITLE = HeaderStyle(font="Helvetica-Bold", size=16.0, color=16777215)


def _caba_trimestral_span_filter(span, _page_num: int) -> bool:
    if span.font in ("Helvetica", "Times-Roman"):
        return True
    if span.color != 16777215:
        return False
    is_title = span.font == _TRIMESTRAL_TITLE.font and abs(span.size - _TRIMESTRAL_TITLE.size) < 0.1
    if not is_title:
        return True
    text = span.text.strip()
    return not text or bool(_TRIMESTRAL_LABEL_RE.match(text))


def _caba_profile(**kwargs) -> StyleProfile:
    # CABA has NO real style headers — everything is entity/footer driven.
    return StyleProfile(
        headers={},
        page_margins=_MARGINS,
        span_filter=_caba_span_filter,
        **kwargs,
    )


DECRETOS = _caba_profile(
    default_section="CABA",
    entity_pattern=_caba_entity_pattern,
    final_line_pattern=_caba_final_line_pattern,
)
TRIMESTRALES = StyleProfile(
    headers={4: _TRIMESTRAL_TITLE},
    page_margins=_MARGINS,
    span_filter=_caba_trimestral_span_filter,
    default_section="TRIMESTRALES",
    entity_exclude_pattern=_TRIMESTRAL_LABEL_RE,
)
COMUNICADOS = _caba_profile(
    default_section="COMUNICADOS Y AVISOS",
    footer_pattern=_caba_vence_footer_pattern,
    entity_from_body_pattern=_caba_third_line_entity_pattern,
)
LICITACIONES = _caba_profile(
    default_section="LICITACIONES",
    footer_pattern=_caba_vence_footer_pattern,
    entity_from_body_pattern=_caba_third_line_entity_pattern,
)
NOTIFICACIONES = _caba_profile(
    default_section="NOTIFICACIONES",
    footer_pattern=_caba_vence_footer_pattern,
    entity_from_body_pattern=_caba_third_line_entity_pattern,
)
EDICTOS = _caba_profile(
    default_section="EDICTOS PARTICULARES",
    footer_pattern=_caba_vence_footer_pattern,
)

_DOT_LEADER_RE = re.compile(r"\.{8,}")

# Bare section-title line that opens each logical sub-document, lowercased.
# "notificaciones" (this codebase's name) prints as "Edictos Oficiales" in the
# PDF; "edictos" prints as "Edictos Particulares". Decretos has no title line
# of its own — it starts wherever the table of contents ends.
_SECTION_MARKERS = {
    "trimestrales": "trimestrales",
    "comunicados": "comunicados y avisos",
    "licitaciones": "licitaciones",
    "notificaciones": "edictos oficiales",
    "edictos": "edictos particulares",
}


def _first_nonblank_line(text: str) -> str:
    for line in text.splitlines():
        stripped = line.strip()
        if stripped:
            return stripped
    return ""


def _is_trailer_page(text: str) -> bool:
    """Colophon ("Boletín Oficial / Jefe de Gobierno / ... Gerente Operativo")
    and GEDO signature sheet ("Hoja Adicional de Firmas") close every edition.
    They are not notices; left in, they became an item "Boletín Oficial" at the
    end of the last section (usually edictos)."""
    low = text.lower()
    if "hoja adicional de firmas" in low:
        return True
    # Colophon text order varies by edition (staff list first or phone list
    # first), so match its fixed content instead of the first line.
    return "ley nº 2.739" in low.replace("n°", "nº") and "jefe de gobierno" in low


def _is_cover_page(text: str) -> bool:
    """Edition cover: first line "Boletín Oficial - Publicación oficial - ..."."""
    first = unicodedata.normalize("NFKC", _first_nonblank_line(text)).lower()
    return first.startswith("boletín oficial - publicación oficial")


def _trailer_start(texts: list[str], floor: int) -> int:
    """Index of the first trailing colophon/signature page (len if none)."""
    end = len(texts)
    while end - 1 >= floor and _is_trailer_page(texts[end - 1]):
        end -= 1
    return end


@lru_cache(maxsize=8)
def _detect_ranges(pdf_path: Path) -> dict[str, range]:
    """
    Locate each logical section's page range by content, not a frozen page number.

    CABA's page count varies day to day (497-812+ pages observed across one
    week) so a page_range calibrated against a single edition breaks on most
    others. Instead: skip the table of contents — its lines end in dot leaders
    ("....... 27"), real content doesn't — then find where each section's own
    bare title line ("Comunicados y Avisos", "Licitaciones", "Edictos
    Oficiales", "Edictos Particulares", "Trimestrales") reappears for real
    after the TOC. Decretos has no such marker; it starts wherever the TOC
    ends and runs until the next section's marker (or end of document, if
    none of the others are present either).
    """
    doc = pymupdf.open(pdf_path)
    n = doc.page_count
    texts = [doc[p].get_text() for p in range(n)]

    def is_toc(page_index: int) -> bool:
        return bool(_DOT_LEADER_RE.search(texts[page_index]))

    # A PDF can bundle a short extra edition in front of the main one
    # (2026-11-24: BO-7500, 6 págs con su propio sumario/colofón/firmas, then
    # BO-7499 from page 7). Detecting from the first TOC put the extra
    # edition's tail plus the main cover+TOC inside decretos. Start from the
    # last cover page instead and say so loudly.
    first = 0
    last_cover = max((p for p in range(1, min(40, n)) if _is_cover_page(texts[p])), default=None)
    if last_cover is not None:
        log.warning(
            "CABA %s: el PDF trae otra edición antes de la principal; "
            "páginas 0-%d no se parsean (ver página %d)",
            pdf_path,
            last_cover - 1,
            last_cover,
        )
        first = last_cover
    toc_start = next((p for p in range(first, min(first + 40, n)) if is_toc(p)), None)
    if toc_start is None:
        log.warning(
            "CABA %s: no table of contents detected, treating whole PDF as decretos",
            pdf_path,
        )
        return {"decretos": range(0, n)}

    content_start = next((p for p in range(toc_start, n) if not is_toc(p)), n)
    end = _trailer_start(texts, content_start)

    starts: dict[str, int] = {"decretos": content_start}
    for seccion, marker in _SECTION_MARKERS.items():
        found = next(
            (
                p
                for p in range(content_start, end)
                if _first_nonblank_line(texts[p]).lower() == marker
            ),
            None,
        )
        if found is not None:
            starts[seccion] = found

    ordered = sorted(starts.items(), key=lambda kv: kv[1])
    ranges: dict[str, range] = {}
    for i, (seccion, start) in enumerate(ordered):
        stop = ordered[i + 1][1] if i + 1 < len(ordered) else end
        ranges[seccion] = range(start, stop)
    return ranges


def _detector(seccion: str) -> Callable[[Path], range]:
    def detect(pdf_path: Path) -> range:
        return _detect_ranges(pdf_path).get(seccion, range(0, 0))

    return detect


# Histórico 2010 (no wireado) — diseño distinto, H4 real por estilo.
DECRETOS_2010 = StyleProfile(
    headers={4: HeaderStyle(font="Helvetica-Bold", size=13.0, color=0)},
    page_margins=_MARGINS,
    span_filter=lambda span, _: (
        span.color == 16777215 or (span.font == "Helvetica" and span.size <= 6.5)
    ),
    default_section="CABA",
    final_line_pattern=re.compile(
        r"^(?!ANEXO\Z)[A-ZÁÉÍÓÚÑ][\wÁÉÍÓÚÑáéíóúñ.]*(\s+[A-ZÁÉÍÓÚÑ][\wÁÉÍÓÚÑáéíóúñ.]*)*"
        r"(\s*-\s*[A-ZÁÉÍÓÚÑ][\wÁÉÍÓÚÑáéíóúñ.]*(\s+[A-ZÁÉÍÓÚÑ][\wÁÉÍÓÚÑáéíóúñ.]*)*)*\Z"
    ),
)

# page_range is detected per-PDF (see _detect_ranges) instead of a frozen
# constant — see docs/calibration-status.md for why.
SECTIONS: dict[str, SectionConfig] = {
    "decretos": SectionConfig(style=DECRETOS, page_range_detector=_detector("decretos")),
    "trimestrales": SectionConfig(style=TRIMESTRALES, page_range_detector=_detector("trimestrales")),
    "comunicados": SectionConfig(style=COMUNICADOS, page_range_detector=_detector("comunicados")),
    "licitaciones": SectionConfig(style=LICITACIONES, page_range_detector=_detector("licitaciones")),
    "notificaciones": SectionConfig(
        style=NOTIFICACIONES, page_range_detector=_detector("notificaciones")
    ),
    "edictos": SectionConfig(style=EDICTOS, page_range_detector=_detector("edictos")),
}
