from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from .types import TextSpan

type SpanFilter = Callable[["TextSpan", int], bool]


@dataclass(frozen=True)
class HeaderStyle:
    """Matches a span by exact (font, size, color) triple."""
    font: str
    size: float   # compared with abs(span.size - style.size) < 0.1
    color: int    # compared exactly


@dataclass
class PageMargins:
    """Clip inset from each page edge, in PDF points. Order: left, top, right, bottom."""
    left: float = 0.0
    top: float = 50.0
    right: float = 0.0
    bottom: float = 50.0


@dataclass
class StyleProfile:
    """
    Manually-authored description of header levels and ignored content
    for a specific Boletín Oficial source.

    headers:
        Maps header level (2, 3, 4) to a HeaderStyle, or a list of alternative
        HeaderStyles when the same semantic level has more than one real
        typographic signature.

    page_margins:
        Default clip margins applied to every page.

    custom_margins:
        Per-page margin overrides (zero-based page numbers).

    span_filter:
        Predicate returning True for spans that must be dropped. Useful for
        white-on-white watermark text or navigational labels like "nuevos".

    h3_as_h2_patterns:
        Substrings that, when found in an H3 span's text (case-insensitive),
        promote it to H2 during splitting (e.g. "PARTIDOS POLÍTICOS").

    default_section:
        `part` to use when the PDF has no detectable H2 (e.g. CABA sub-docs
        with headers={}).

    final_line_pattern:
        Regex for the closing line of an item body. Province-specific
        (Nación: "e. … N° … v. …"; Córdoba: "N dias - N …"). None → fall
        back to Item's Nación-only validator.

    entity_pattern:
        Regex that opens a new item when there is no per-notice header
        (e.g. judicial edicts starting with "POR N DIAS - …").

    body_start_pattern:
        Regex for the first line of a notice body, in sections where some
        notices have a bold title and some do not (GBA oficial: "POR 5 DÍAS -
        ..." with no title in TRANSFERENCIAS). It opens an item, unless the
        current one has not had such a line yet: then it belongs to its title.

    footer_pattern:
        Symmetric to entity_pattern: closes the current item on a consistent
        trailer line when openings are too variable to regex.

    entity_from_body_pattern:
        Optional regex (with capture groups) to replace a truncated
        entity placeholder with a real name found in the body.

    entity_exclude_pattern:
        Regex for spans that share H4 style but are bold body labels
        (e.g. Neuquén "Localidad:") — do not treat as entity headers.

    entity_label_prefix_pattern:
        Regex for a boilerplate label (e.g. Nación "NUEVOS"/"ANTERIORES") that
        PyMuPDF/_merge.py glued onto the following H4 entity name. Stripped only
        when the H4 span spans more than one text line (label on its own line)
        and something remains after the label. A block whose only heading is the
        bare label keeps it as entity - never dropped.

    table_exclude_pattern:
        Regex searched in the markdown of each table detected by
        page.find_tables(). A match means "this is page layout, not a table":
        it is ignored and the text inside is read as normal text. Córdoba's
        cover is detected as one table as wide as the page that also covers
        the first notice, so what is not content goes in span_filter.
    header_continuation_tolerance:
        Per-level max vertical gap (PDF points) to merge a same-level header
        span as a multiline title continuation. Set a level to 0 to disable.

    reading_order:
        "layout" (default) orders blocks with the column detector. "stream"
        takes the text lines in the order the PDF stores them: needed for the
        3-4 column designs of 2010-2017, where the detector mixes columns
        (see parser/_stream.py).

    stream_tables:
        With reading_order="stream", render detected tables as markdown. Off
        for multi-column pages, where find_tables() takes columns for cells.

    notice_open_pattern / notice_close_pattern:
        Invisible markers around each notice (Nación "#I123I#" / "#F123F#").
        When set they alone delimit items; H4 only names them. Requires
        reading_order="stream".

    unmarked_sections:
        With markers: sections whose notices have none (Nación SUCESIONES: one
        table per court, closed by its own footer_pattern line).

    banded:
        The page is a pile of horizontal bands, each with its own columns (Córdoba
        municipalidades: one per municipality, or per notice). Without it, the
        left column is read to the bottom and halves of different notices get
        joined. Not for running text, where the columns are independent.

    known_sections:
        Canonical H2 names. A header equal to one of them once spaces, case and
        accents are ignored takes that spelling (GBA 2014: "Li ci tacio nes").
    """

    headers: dict[int, HeaderStyle | list[HeaderStyle]]
    page_margins: PageMargins = field(default_factory=PageMargins)
    custom_margins: dict[int, PageMargins] = field(default_factory=dict)
    span_filter: SpanFilter = field(default_factory=lambda: lambda _s, _p: False)
    h3_as_h2_patterns: list[str] = field(default_factory=list)

    default_section: str | None = None
    final_line_pattern: re.Pattern[str] | None = None
    entity_pattern: re.Pattern[str] | None = None
    body_start_pattern: re.Pattern[str] | None = None
    footer_pattern: re.Pattern[str] | None = None
    entity_from_body_pattern: re.Pattern[str] | None = None
    entity_exclude_pattern: re.Pattern[str] | None = None
    entity_label_prefix_pattern: re.Pattern[str] | None = None
    table_exclude_pattern: re.Pattern[str] | None = None
    header_continuation_tolerance: dict[int, float] = field(
        default_factory=lambda: {2: 20.0, 3: 20.0, 4: 20.0}
    )
    reading_order: Literal["layout", "stream"] = "layout"
    stream_tables: bool = False
    # Stream order only: the page is one table, so a row is one line whatever its gaps.
    stream_rows: bool = False
    notice_open_pattern: re.Pattern[str] | None = None
    notice_close_pattern: re.Pattern[str] | None = None
    unmarked_sections: tuple[str, ...] = ()
    known_sections: tuple[str, ...] = ()
    banded: bool = False

    def __post_init__(self) -> None:
        if (self.notice_open_pattern is None) != (self.notice_close_pattern is None):
            raise ValueError("notice_open_pattern y notice_close_pattern van juntos")
        if self.notice_open_pattern is not None and self.reading_order != "stream":
            raise ValueError('los marcadores de aviso requieren reading_order="stream"')

    def header_level_for(self, font: str, size: float, color: int) -> int | None:
        for level, style_or_list in self.headers.items():
            styles = (
                style_or_list
                if isinstance(style_or_list, list)
                else [style_or_list]
            )
            for style in styles:
                if (
                    font == style.font
                    and abs(size - style.size) < 0.1
                    and color == style.color
                ):
                    return level
        return None

    def margins_for_page(self, page_num: int) -> PageMargins:
        return self.custom_margins.get(page_num, self.page_margins)
