"""
StyleProfiles for Boletín Oficial Provincia de Neuquén.

Calibrated on 2026-05-19 PDF. Neuquén publishes a single unified PDF per
edition; page_range skips the cover (page 0).
"""

from __future__ import annotations

import re

from gaceta.parser.profile import HeaderStyle, PageMargins, StyleProfile

from .config import SectionConfig

BASE_URL = "https://boficial.neuquen.gov.ar"
LIST_URL = "https://boficial.neuquen.gov.ar/Boletines"

_TEAL = 2301728

COMPLETO = StyleProfile(
    headers={
        2: HeaderStyle(font="Verdana-Bold", size=13.0, color=_TEAL),
        3: HeaderStyle(font="Verdana-Bold", size=12.0, color=_TEAL),
        4: HeaderStyle(font="Arial-BoldMT", size=12.0, color=_TEAL),
    },
    page_margins=PageMargins(left=0, top=50, right=0, bottom=40),
    span_filter=lambda span, _: (
        (span.font == "Arial-BoldMT" and round(span.size, 1) == 10.0)
        or span.color == 16777215
        or set(span.text.strip()) <= {"_"}
    ),
    final_line_pattern=re.compile(r"^\d+p\s+\d{2}-\d{2}-\d{2}\s*\Z", re.IGNORECASE),
    entity_exclude_pattern=re.compile(
        r".*:\s*\Z|^ORDEN DEL D[IÍ]A\Z|^[a-z]{1,3}\Z", re.IGNORECASE
    ),
)

SECTIONS: dict[str, SectionConfig] = {
    # page_range from sample.py:886 — skip cover (page 0).
    "completo": SectionConfig(style=COMPLETO, page_range=range(1, 10)),
}
