"""
Per-page PDF extraction pipeline.

iter_pages() is the shared engine for both GacetaParser.split() and
GacetaParser.render_colors(). The classify flag controls whether spans
get their header_level assigned from the profile (split) or left as None
so render_colors can group them purely by style_key.
"""

from __future__ import annotations

import re
import string
from pathlib import Path
from typing import Iterator, Literal

import pymupdf  # type: ignore

from ._layout import AreaBasedLayoutDetector, column_boxes
from ._merge import (
    MergingConfig,
    align_blocks_coordinate,
    merge_header_spans_in_paragraphs,
    merge_overlapping_blocks,
    merge_paragraphs,
    merge_spans_horizontal,
    merge_spans_vertical,
)
from .profile import StyleProfile
from .types import Block, TextParagraph, TextSpan

_WHITE = set(string.whitespace)
_NOT_TEXT = re.compile(r"<br>|Col\d+|[\W_]+")
_LINK_OVERLAP_THRESHOLD = 0.95


def iter_pages(
    pdf: str | Path,
    pages: list[int] | None,
    profile: StyleProfile,
    config: MergingConfig,
    classify: bool = True,
) -> Iterator[tuple[pymupdf.Page, pymupdf.Rect, list[Block]]]:
    """
    Open the PDF and yield (page, clip, blocks) for each selected page.

    When classify=True (default for split), spans get header_level assigned
    from the profile. When classify=False (for render_colors), all spans
    have header_level=None so they can be grouped by raw style_key.
    """
    doc = pymupdf.open(pdf)
    layout_detector = AreaBasedLayoutDetector()

    if pages is None:
        pages = list(range(doc.page_count))

    try:
        for page_num in pages:
            page = doc[page_num]
            page.remove_rotation()

            margins = profile.margins_for_page(page_num)
            clip = page.rect + (margins.left, margins.top, -margins.right, -margins.bottom)

            table_bboxes, table_blocks = _extract_tables(page, clip, profile.table_exclude_pattern)
            h_line_bboxes = _extract_hline_bboxes(page, clip, table_bboxes)

            links = [lnk for lnk in page.get_links() if lnk["kind"] == 2]

            ordered: list[Block] = []
            for band in _bands(page, clip, profile):
                text_page = page.get_textpage(flags=pymupdf.TEXT_ACCURATE_BBOXES, clip=band)
                text_bboxes = column_boxes(
                    page,
                    textpage=text_page,
                    header_margin=0,
                    footer_margin=0,
                    ignore_images=True,
                    dividers=[h for h in h_line_bboxes if _centre_in(h, band)],
                )

                blocks: list[Block] = []
                for text_bbox in text_bboxes:
                    spans, filtered = _extract_spans_for_region(
                        page_num, text_page, text_bbox, links, profile
                    )
                    spans = [s for s in spans if not any(s.bbox.intersects(tb) for tb in table_bboxes)]
                    if not spans:
                        continue

                    if filtered:
                        # Without the page header a full-width box can be one short
                        # title of the left column; at full width it sorted last.
                        text_bbox = _bounds(spans)

                    if classify:
                        _classify_spans(spans, profile)

                    merged = merge_spans_vertical(spans, config)
                    paragraphs = merge_spans_horizontal(merged, config)
                    paragraphs = merge_header_spans_in_paragraphs(paragraphs)
                    paragraphs = merge_paragraphs(paragraphs, config)

                    if paragraphs:
                        blocks.append(Block(bbox=text_bbox, paragraphs=paragraphs))

                blocks.extend(t for t in table_blocks if _centre_in(t.bbox, band))

                for i, block in enumerate(blocks):
                    block.order = i

                align_blocks_coordinate(blocks, "y0")
                align_blocks_coordinate(blocks, "x0")
                merged_blocks = merge_overlapping_blocks(blocks, config.block_merge_tolerance)
                ordered += layout_detector.detect_layout(page, merged_blocks, band)

            yield page, clip, ordered
    finally:
        doc.close()


# Blank lines between paragraphs measure 12-15 pt.
_BAND_GAP = 20.0


def _centre_in(bbox: pymupdf.Rect, band: pymupdf.Rect) -> bool:
    return bool(band.y0 <= (bbox[1] + bbox[3]) / 2 < band.y1)


def _bands(page: pymupdf.Page, clip: pymupdf.Rect, profile: StyleProfile) -> list[pymupdf.Rect]:
    """Horizontal bands to read one after the other, each with its own columns.

    A title in the left column opens a band when the right column is empty just
    above it, by more than a paragraph break: the previous text ended in both.
    """
    if not profile.banded:
        return [clip]
    text_page = page.get_textpage(flags=pymupdf.TEXT_ACCURATE_BBOXES, clip=clip)
    spans, _ = _extract_spans_for_region(page.number, text_page, clip, [], profile)
    _classify_spans(spans, profile)
    middle = (clip.x0 + clip.x1) / 2 - 15
    right = [s for s in spans if s.bbox.x0 > middle]
    cuts = [clip.y0]
    for top in sorted(
        s.bbox.y0 for s in spans if s.header_level is not None and s.bbox.x0 <= middle
    ):
        text_above = any(s.bbox.y1 > top - _BAND_GAP and s.bbox.y0 < top - 3 for s in right)
        # Two notices starting side by side: the left one goes on in the right column.
        title_beside = any(s.header_level is not None and abs(s.bbox.y0 - top) < 3 for s in right)
        if not text_above and not title_beside and top - 2 > cuts[-1]:
            cuts.append(top - 2)  # "º" rises above the box of its own title
    cuts.append(clip.y1)
    return [pymupdf.Rect(clip.x0, a, clip.x1, b) for a, b in zip(cuts, cuts[1:], strict=False)]


def _extract_spans_for_region(
    page_num: int,
    text_page: pymupdf.TextPage,
    clip: pymupdf.Rect,
    links: list[dict],
    profile: StyleProfile,
) -> tuple[list[TextSpan], bool]:
    """Raw spans of a text region with the profile filter and link matching applied.

    The second value tells whether span_filter dropped any.
    """
    filtered = False
    remaining_links = links.copy()
    raw_blocks = [
        b
        for b in text_page.extractDICT()["blocks"]
        if b["type"] == 0 and not pymupdf.Rect(b["bbox"]).is_empty
    ]

    spans: list[TextSpan] = []
    for _block in raw_blocks:
        for _line in _block["lines"]:
            for _span in _line["spans"]:
                bbox = pymupdf.Rect(_span["bbox"])
                mid_point = (bbox.tl + bbox.br) / 2

                span = TextSpan(
                    font=_span["font"],
                    size=_span["size"],
                    color=_span["color"],
                    text=_span["text"],
                    ascender=_span["ascender"],
                    descender=_span["descender"],
                    origin=_span["origin"],
                    bbox=bbox,
                    is_monospace=bool(_span["flags"] & 2**3),
                    is_italic=bool(_span["flags"] & 2**1),
                    is_bold=bool(_span["flags"] & 2**4),
                    align=_calculate_alignment(bbox, clip),
                )

                if mid_point not in clip:
                    continue
                if _WHITE.issuperset(span.text):
                    continue
                if profile.span_filter(span, page_num):
                    filtered = True
                    continue

                for i, lnk in enumerate(remaining_links):
                    if _overlap_ratio(span.bbox, lnk["from"]) >= _LINK_OVERLAP_THRESHOLD:
                        if "uri" in lnk:
                            span.uri = lnk["uri"]
                        remaining_links.pop(i)
                        break

                spans.append(span)

    return spans, filtered


def _bounds(spans: list[TextSpan]) -> pymupdf.Rect:
    bbox = pymupdf.Rect(spans[0].bbox)
    for span in spans[1:]:
        bbox |= span.bbox
    return bbox


def _classify_spans(spans: list[TextSpan], profile: StyleProfile) -> None:
    """Assign header_level to each span based on the profile (in-place)."""
    for span in spans:
        span.header_level = profile.header_level_for(span.font, span.size, span.color)


def _extract_tables(
    page: pymupdf.Page,
    clip: pymupdf.Rect,
    exclude_pattern: re.Pattern[str] | None = None,
) -> tuple[list[pymupdf.Rect], list[Block]]:
    """Detect tables and build a synthetic text Block per table carrying its
    markdown rendering, so table content survives into Item.body instead of being
    silently dropped. Previously, table bboxes were only used to exclude spans that
    intersected them (to keep gridlines/cells out of the text stream) - the actual
    table content was never captured anywhere, a real content-loss bug confirmed on
    live 2026 Nación PDFs (e.g. a "TASA ACTIVA" interest-rate table on
    nacion/2026-05-20-primera.pdf page 55 vanished entirely from its item's body).

    The synthetic span uses font="__table__" so it never matches a real header
    style and never merges with real text spans via TextSpan.same_style() - it
    flows through the existing block ordering/merging pipeline like any other text
    block, and ItemSplitter appends it to the active item's body like any span with
    header_level=None.
    """
    bboxes: list[pymupdf.Rect] = []
    table_blocks: list[Block] = []
    for table in page.find_tables(clip=clip):
        bbox = pymupdf.Rect(table.bbox) | pymupdf.Rect(table.header.bbox)
        markdown = table.to_markdown().strip()
        # Page layout taken for a table: leave its text to the normal flow.
        if exclude_pattern is not None and exclude_pattern.search(markdown):
            continue
        if not _keeps_its_text(markdown, page.get_text(clip=bbox)):
            continue
        bboxes.append(bbox)
        if not markdown:
            continue
        span = TextSpan(
            font="__table__",
            size=0.0,
            color=0,
            text=markdown,
            ascender=0.0,
            descender=0.0,
            origin=(bbox.x0, bbox.y0),
            bbox=bbox,
        )
        paragraph = TextParagraph(bbox=bbox, spans=[span])
        table_blocks.append(Block(bbox=bbox, paragraphs=[paragraph]))
    return bboxes, table_blocks


def _keeps_its_text(markdown: str, inside: str) -> bool:
    """False when the rendering drops or repeats the text it covers.

    Underlines and boxes in running text are detected as tables whose cells
    overlap: CABA 2014 came out with each paragraph twice.
    """
    rendered = len(_NOT_TEXT.sub("", markdown))
    real = len(_NOT_TEXT.sub("", inside))
    if real < 40:
        return True
    return 0.8 <= rendered / real <= 1.25


def _extract_hline_bboxes(
    page: pymupdf.Page,
    clip: pymupdf.Rect,
    table_bboxes: list[pymupdf.Rect],
) -> list[pymupdf.Rect]:
    """Extract horizontal line bboxes to use as column dividers."""
    lines = []
    for drawing in page.get_drawings():
        if drawing["rect"] not in clip:
            continue
        items = drawing.get("items")
        if not items or len(items) != 1 or items[0][0] != "l":
            continue
        rect = drawing["rect"]
        if abs(rect.y0 - rect.y1) > 1e-4:
            continue
        if any(_line_touches_rect(rect, tb) for tb in table_bboxes):
            continue
        lines.append(rect)
    return lines


def _line_touches_rect(line: pymupdf.Rect, rect: pymupdf.Rect, tol: float = 1e-5) -> bool:
    if abs(line.y0 - line.y1) > tol:
        return False
    y = line.y0
    if not (rect.y0 - tol <= y <= rect.y1 + tol):
        return False
    return not (max(line.x0, line.x1) < rect.x0 or min(line.x0, line.x1) > rect.x1)


def _overlap_ratio(rect1: pymupdf.Rect, rect2: pymupdf.Rect) -> float:
    r1 = pymupdf.Rect(rect1.x0, rect1.y0, rect1.x1, rect1.y1)
    r2 = pymupdf.Rect(rect2.x0, rect2.y0, rect2.x1, rect2.y1)
    inter = r1.intersect(r2)
    inter_area = abs(inter)
    if inter_area == 0:
        return 0.0
    return inter_area / min(abs(r1), abs(r2))


def _calculate_alignment(
    span_bbox: pymupdf.Rect,
    clip_bbox: pymupdf.Rect,
    tolerance: float = 5.0,
) -> Literal["left", "center", "right", "justify"]:
    clip_width = clip_bbox.width
    span_width = span_bbox.width

    if span_width >= clip_width * 0.95:
        return "justify"

    span_center = span_bbox.x0 + span_width / 2
    clip_center = clip_bbox.x0 + clip_width / 2
    dist_left = abs(span_bbox.x0 - clip_bbox.x0)
    dist_center = abs(span_center - clip_center)
    dist_right = abs(span_bbox.x1 - clip_bbox.x1)
    min_dist = min(dist_left, dist_center, dist_right)

    if min_dist <= tolerance:
        if min_dist == dist_left:
            return "left"
        elif min_dist == dist_center:
            return "center"
        else:
            return "right"

    return "left"
