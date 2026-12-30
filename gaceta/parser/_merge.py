"""
Span, paragraph and block merging functions.

All functions are module-level (not methods) so they can be unit-tested
independently of GacetaParser. Adapted from boletin/boletin/pdf_parser/main.py.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

import pymupdf  # type: ignore

from .types import Block, TextParagraph, TextSpan


@dataclass
class MergingConfig:
    span_vertical_tolerance: float = 5.0
    paragraph_vertical_tolerance: float = 3.0
    paragraph_horizontal_tolerance: float = 3.0
    block_merge_tolerance: float = 12.0


# ─── Span merging ─────────────────────────────────────────────────────────────


def merge_spans_vertical(spans: list[TextSpan], config: MergingConfig) -> list[TextSpan]:
    """
    Merge spans that wrap across lines of the same visual style.

    Two spans are merged when they share the same style, are vertically adjacent,
    and their alignment is compatible (e.g. justify → left for the last line of
    a justified paragraph, or matching non-left alignment for centered/right text).
    """
    y_delta = config.span_vertical_tolerance
    sorted_spans = sorted(spans, key=lambda s: (s.bbox.y0, s.bbox.x0))
    merged: list[TextSpan] = []
    current = sorted_spans[0]
    last_align = current.align

    for nxt in sorted_spans[1:]:
        style_ok = current.same_style(nxt)
        adjacent = abs(nxt.bbox.y0 - current.bbox.y1) <= y_delta
        align_ok = (
            last_align != "left" and last_align == nxt.align
            or last_align == "justify" and nxt.align == "left"
        )

        if style_ok and adjacent and align_ok:
            current = TextSpan(
                font=current.font,
                size=current.size,
                color=current.color,
                text=current.text + " " + nxt.text,
                ascender=current.ascender,
                descender=current.descender,
                origin=current.origin,
                bbox=current.bbox | nxt.bbox,
                is_bold=current.is_bold,
                is_italic=current.is_italic,
                is_monospace=current.is_monospace,
                header_level=current.header_level,
                align=nxt.align,
                uri=current.uri or nxt.uri,
            )
        else:
            merged.append(current)
            current = nxt

        last_align = nxt.align

    merged.append(current)
    return merged


def merge_spans_horizontal(spans: list[TextSpan], config: MergingConfig) -> list[TextParagraph]:
    """Group spans that are on the same visual line into TextParagraph objects."""
    y_delta = config.span_vertical_tolerance
    sorted_spans = sorted(spans, key=lambda s: (s.bbox.y0, s.bbox.x0))

    paragraphs: list[TextParagraph] = []
    current_spans = [sorted_spans[0]]
    current_bbox = sorted_spans[0].bbox

    for span in sorted_spans[1:]:
        prev = current_spans[-1]
        same_line = (
            abs(span.bbox.y0 - prev.bbox.y0) <= y_delta
            or abs(span.bbox.y1 - prev.bbox.y1) <= y_delta
        )
        if same_line:
            current_spans.append(span)
            current_bbox = current_bbox | span.bbox
        else:
            paragraphs.append(TextParagraph(bbox=current_bbox, spans=current_spans))
            current_spans = [span]
            current_bbox = span.bbox

    paragraphs.append(TextParagraph(bbox=current_bbox, spans=current_spans))
    return paragraphs


def merge_header_spans_in_paragraphs(
    paragraphs: list[TextParagraph],
) -> list[TextParagraph]:
    """Merge consecutive single-span paragraphs that share the same header level and style."""
    if not paragraphs:
        return paragraphs

    result: list[TextParagraph] = []
    i = 0
    while i < len(paragraphs):
        cur = paragraphs[i]
        if (
            len(cur.spans) == 1
            and cur.spans[0].header_level is not None
            and i + 1 < len(paragraphs)
        ):
            nxt = paragraphs[i + 1]
            cs, ns = cur.spans[0], nxt.spans[0]
            if (
                len(nxt.spans) == 1
                and ns.header_level == cs.header_level
                and cs.same_style(ns)
            ):
                merged_span = TextSpan(
                    font=cs.font,
                    size=cs.size,
                    color=cs.color,
                    text=cs.text + " " + ns.text,
                    ascender=cs.ascender,
                    descender=cs.descender,
                    origin=cs.origin,
                    bbox=cs.bbox | ns.bbox,
                    is_bold=cs.is_bold,
                    is_italic=cs.is_italic,
                    is_monospace=cs.is_monospace,
                    header_level=cs.header_level,
                    align=cs.align,
                    uri=cs.uri or ns.uri,
                )
                result.append(TextParagraph(bbox=cur.bbox | nxt.bbox, spans=[merged_span]))
                i += 2
                continue
        result.append(cur)
        i += 1
    return result


def merge_paragraphs(
    paragraphs: list[TextParagraph], config: MergingConfig
) -> list[TextParagraph]:
    """Merge vertically adjacent paragraphs that belong to the same logical text block."""
    if len(paragraphs) <= 1:
        return paragraphs

    _continuation = [
        r"^\d+\.?\s*",
        r"^[•\-●]\s*",
        r"^\$\s*",
        r"^[A-Z][a-z]+\s+[A-Z][a-z]+",
    ]

    def should_merge(cur: TextParagraph, nxt: TextParagraph) -> bool:
        v_close = abs(cur.bbox.y1 - nxt.bbox.y0) <= config.paragraph_vertical_tolerance
        h_aligned = abs(cur.bbox.x0 - nxt.bbox.x0) <= config.paragraph_horizontal_tolerance
        cur_text = "".join(s.text for s in cur.spans).strip()
        nxt_text = "".join(s.text for s in nxt.spans).strip()
        ends_punct = bool(cur_text) and cur_text[-1] in ".!?:"
        continues = any(re.match(p, nxt_text) for p in _continuation)
        return v_close and (
            h_aligned or (not ends_punct and (nxt_text[:1].islower() or continues))
        )

    result: list[TextParagraph] = []
    current = paragraphs[0]
    for nxt in paragraphs[1:]:
        if should_merge(current, nxt):
            current = TextParagraph(
                bbox=current.bbox | nxt.bbox,
                spans=current.spans + nxt.spans,
            )
        else:
            result.append(current)
            current = nxt
    result.append(current)
    return result


# ─── Block merging ─────────────────────────────────────────────────────────────


def align_blocks_coordinate(
    blocks: list[Block],
    coordinate: Literal["x0", "y0"],
    tolerance: float = 9.0,
) -> None:
    """Snap blocks that are nearly co-aligned to the same coordinate (in-place)."""
    if len(blocks) <= 1:
        return

    sorted_blocks = sorted(blocks, key=lambda b: getattr(b.bbox, coordinate))
    groups: list[list[Block]] = []
    current_group = [sorted_blocks[0]]

    for i in range(1, len(sorted_blocks)):
        diff = abs(
            getattr(sorted_blocks[i].bbox, coordinate)
            - getattr(sorted_blocks[i - 1].bbox, coordinate)
        )
        if diff <= tolerance:
            current_group.append(sorted_blocks[i])
        else:
            groups.append(current_group)
            current_group = [sorted_blocks[i]]
    groups.append(current_group)

    for group in groups:
        if not group:
            continue
        min_val = min(getattr(b.bbox, coordinate) for b in group)
        for b in group:
            bbox = b.bbox
            if coordinate == "x0":
                b.bbox = pymupdf.Rect(min_val, bbox.y0, bbox.x1, bbox.y1)
            else:
                b.bbox = pymupdf.Rect(bbox.x0, min_val, bbox.x1, bbox.y1)


def merge_overlapping_blocks(
    blocks: list[Block], tolerance: float = 12.0
) -> list[Block]:
    """Iteratively merge blocks that overlap or contain one another."""
    if len(blocks) <= 1:
        return [b for b in blocks if b.paragraphs]

    while True:
        did_merge = False
        sorted_blocks = sorted(
            blocks, key=lambda b: b.bbox.width * b.bbox.height, reverse=True
        )
        result: list[Block] = []
        used: set[int] = set()

        for i in range(len(sorted_blocks)):
            if i in used:
                continue
            master = sorted_blocks[i]
            for j in range(i + 1, len(sorted_blocks)):
                if j in used:
                    continue
                if _should_merge(master, sorted_blocks[j], tolerance):
                    master = _merge_blocks(master, sorted_blocks[j])
                    used.add(j)
                    did_merge = True
            result.append(master)

        blocks = result
        if not did_merge:
            break

    return sorted(
        [b for b in blocks if b.paragraphs],
        key=lambda b: (b.bbox.y0, b.bbox.x0),
    )


def _is_contained_in(block: Block, other: Block, tolerance: float = 1.0) -> bool:
    return (
        block.bbox.x0 >= other.bbox.x0 - tolerance
        and block.bbox.y0 >= other.bbox.y0 - tolerance
        and block.bbox.x1 <= other.bbox.x1 + tolerance
        and block.bbox.y1 <= other.bbox.y1 + tolerance
    )


def _should_merge(a: Block, b: Block, tolerance: float) -> bool:
    ctol = 1.0
    if _is_contained_in(a, b, ctol) or _is_contained_in(b, a, ctol):
        return True
    v_overlap = a.bbox.y0 - tolerance <= b.bbox.y1 and b.bbox.y0 - tolerance <= a.bbox.y1
    h_overlap = a.bbox.x0 <= b.bbox.x1 and b.bbox.x0 <= a.bbox.x1
    return v_overlap and h_overlap


def _merge_blocks(a: Block, b: Block) -> Block:
    ctol = 1.0
    if _is_contained_in(a, b, ctol):
        new_bbox = b.bbox
    elif _is_contained_in(b, a, ctol):
        new_bbox = a.bbox
    else:
        new_bbox = a.bbox | b.bbox

    combined = sorted(
        a.paragraphs + b.paragraphs,
        key=lambda p: (p.bbox.y0, p.bbox.x0),
    )
    return Block(bbox=new_bbox, paragraphs=combined, order=min(a.order, b.order))
