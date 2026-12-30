"""Reading-order extraction from the PDF content stream (`reading_order="stream"`).

The layout engine in _extract.py is calibrated for the current one/two-column
designs. On the 3-4 column editions of 2010-2017 it interleaves columns: on
Nación 2014-2016 only about half of the notices came out whole. In those PDFs
the content stream already is the reading order, so each text line becomes one
span, in stream order, and ItemSplitter runs unchanged on top.

Nación wraps every notice in invisible markers (`#I4664106I# ... #F4664106F#`).
In some designs they are anchored objects written at the end of the page's
stream; those are put back where they are drawn.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import pymupdf

from .profile import StyleProfile
from .types import Block, TextParagraph, TextSpan

_WHITE_TEXT = 16777215
_EDGE_TOLERANCE = 12.0


@dataclass
class _Page:
    number: int
    rect: pymupdf.Rect
    lines: list[TextSpan]
    # (index in `lines` where the stream has the marker, marker)
    markers: list[tuple[int, TextSpan]]


def iter_stream_pages(
    pdf: str | Path, pages: list[int] | None, profile: StyleProfile
) -> Iterator[tuple[int, list[Block]]]:
    """Yield (page_number, [Block]) with one paragraph per text line."""
    with pymupdf.open(pdf) as doc:
        parsed: list[_Page] = []
        for page_num in pages if pages is not None else range(doc.page_count):
            page = doc[page_num]
            page.remove_rotation()
            lines, markers = _page_lines(page, page_num, profile)
            if profile.stream_tables:
                lines, markers = _tables_as_markdown(page, lines, markers, profile)
            parsed.append(_Page(page_num, page.rect, lines, markers))

        edges = _column_edges(parsed, profile)
        anchored = _markers_are_anchored(parsed, profile)
        for item in parsed:
            spans = _place_markers(item.lines, item.markers, edges, anchored, profile)
            paragraphs = [TextParagraph(bbox=s.bbox, spans=[s]) for s in spans]
            block = [Block(bbox=item.rect, paragraphs=paragraphs)] if paragraphs else []
            yield item.number, block


def _page_lines(
    page: pymupdf.Page, page_num: int, profile: StyleProfile
) -> tuple[list[TextSpan], list[tuple[int, TextSpan]]]:
    """Visible lines, plus markers as (index in `lines` where the stream had them, span)."""
    margins = profile.margins_for_page(page_num)
    clip = page.rect + (margins.left, margins.top, -margins.right, -margins.bottom)
    lines: list[TextSpan] = []
    markers: list[tuple[int, TextSpan]] = []
    for block in page.get_text("dict", flags=pymupdf.TEXTFLAGS_TEXT)["blocks"]:
        start = len(lines)
        for line in block.get("lines", []):
            kept: list[TextSpan] = []
            for raw in _coalesce(line["spans"]):
                if not raw["text"].strip():
                    if kept:  # keep the word gap between two styled runs
                        kept[-1].text += " "
                    continue
                span = _to_span(raw)
                rest = _pull_markers(span, len(lines), markers, profile)
                if rest is None or (span.bbox.tl + span.bbox.br) / 2 not in clip:
                    continue
                span.text = rest
                if profile.span_filter(span, page_num):
                    continue
                span.header_level = profile.header_level_for(span.font, span.size, span.color)
                kept.append(span)
            if not kept:
                continue
            joined = _join_line(kept)
            if len(lines) > start and _same_row(lines[-1], joined, profile.stream_rows):
                # A loosely justified row comes as one "line" per word.
                lines[-1].text += " "
                lines[-1] = _join_line([lines[-1], joined])
            else:
                lines.append(joined)
    return lines, markers


_CUT_MARKER = re.compile(r"#[IF]?\d*$")


def _coalesce(raws: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Join consecutive runs of one style: a marker can come as "#I4667" + "620I#".

    The two halves of a marker are joined even across fonts (seen in 2014).
    """
    out: list[dict[str, Any]] = []
    for raw in raws:
        last = out[-1] if out else None
        if (
            last
            and last["color"] == raw["color"]
            and abs(last["size"] - raw["size"]) < 0.1
            and (last["font"] == raw["font"] or _CUT_MARKER.search(last["text"]))
        ):
            bbox = pymupdf.Rect(last["bbox"]) | pymupdf.Rect(raw["bbox"])
            out[-1] = {**last, "text": last["text"] + raw["text"], "bbox": tuple(bbox)}
        else:
            out.append(raw)
    return out


def _to_span(raw: dict[str, Any]) -> TextSpan:
    return TextSpan(
        font=raw["font"],
        size=raw["size"],
        color=raw["color"],
        text=raw["text"],
        ascender=raw["ascender"],
        descender=raw["descender"],
        origin=raw["origin"],
        bbox=pymupdf.Rect(raw["bbox"]),
        is_bold=bool(raw["flags"] & 2**4) or "Bd" in raw["font"] or "Bold" in raw["font"],
    )


def _pull_markers(
    span: TextSpan, index: int, out: list[tuple[int, TextSpan]], profile: StyleProfile
) -> str | None:
    """Move the markers in `span` to `out`. Returns the visible text left, or None.

    White text around a marker is typesetting residue ("% 2 %", "#N68487/14N#").
    """
    if profile.notice_open_pattern is None or profile.notice_close_pattern is None:
        return span.text
    found = [
        *profile.notice_open_pattern.finditer(span.text),
        *profile.notice_close_pattern.finditer(span.text),
    ]
    if not found:
        return span.text
    for match in sorted(found, key=lambda m: m.start()):
        out.append((index, replace(span, text=match.group(0), header_level=None)))
    if span.color == _WHITE_TEXT:
        return None
    text = profile.notice_open_pattern.sub(" ", span.text)
    text = profile.notice_close_pattern.sub(" ", text)
    return text if text.strip() else None


def _same_row(left: TextSpan, right: TextSpan, whole_rows: bool) -> bool:
    """Next word of the row.

    A wide gap starts another piece (a right-aligned seal), except in a page
    that is one big table, where it only separates two cells of the same row.
    """
    gap = right.bbox.x0 - left.bbox.x1
    if abs(left.bbox.y0 - right.bbox.y0) >= 1.0 or gap < -1.0:
        return False
    return whole_rows or gap <= 3 * left.size


def _join_line(spans: list[TextSpan]) -> TextSpan:
    """One span per visual line. It is a header only if every run in it is."""
    first = spans[0]
    if len(spans) == 1:
        return first
    bbox = pymupdf.Rect(first.bbox)
    for span in spans[1:]:
        bbox |= span.bbox
    levels = {s.header_level for s in spans}
    return replace(
        first,
        text="".join(s.text for s in spans),
        bbox=bbox,
        header_level=first.header_level if len(levels) == 1 else None,
        is_bold=all(s.is_bold for s in spans),
    )


def _is_open(marker: TextSpan, profile: StyleProfile) -> bool:
    return bool(profile.notice_open_pattern and profile.notice_open_pattern.match(marker.text))


def _markers_are_anchored(pages: list[_Page], profile: StyleProfile) -> bool:
    """True when the stream has the markers piled up instead of around their notice.

    Piled-up markers show as an open immediately followed by its close. In
    documents with inline markers that never happens.
    """
    empty = closes = 0
    for page in pages:
        previous: tuple[int, TextSpan] | None = None
        for index, marker in page.markers:
            if _is_open(marker, profile):
                previous = (index, marker)
                continue
            closes += 1
            if previous is not None and previous[0] == index:
                empty += 1
            previous = None
    return empty > 0.1 * closes


def _column_edges(pages: list[_Page], profile: StyleProfile) -> list[float]:
    """Left edge of each text column: where the document draws its open markers."""
    xs = sorted(m.bbox.x0 for page in pages for _, m in page.markers if _is_open(m, profile))
    groups: list[list[float]] = []
    for x in xs:
        if groups and x - groups[-1][-1] <= _EDGE_TOLERANCE:
            groups[-1].append(x)
        else:
            groups.append([x])
    return [g[0] for g in groups if len(g) >= max(2, 0.02 * len(xs))] or [0.0]


def _column_of(x: float, edges: list[float]) -> int:
    return max((i for i, edge in enumerate(edges) if edge <= x + _EDGE_TOLERANCE), default=0)


def _place_markers(
    lines: list[TextSpan],
    markers: list[tuple[int, TextSpan]],
    edges: list[float],
    anchored: bool,
    profile: StyleProfile,
) -> list[TextSpan]:
    """Merge the markers into the lines.

    Anchored markers go where they are drawn. So do section titles, which sit
    in their own frame and can come last in the stream even when the markers
    are inline.
    """
    if not markers:
        return lines
    titles = [line for line in lines if line.header_level in (2, 3)]
    text: list[TextSpan] = []
    moved: list[int] = []  # index in `lines` -> index in `text`
    for line in lines:
        moved.append(len(text))
        if line.header_level not in (2, 3):
            text.append(line)
    moved.append(len(text))

    placed = [(_slot(title, text, edges, len(text)), title) for title in titles]
    if anchored:
        slots = [(_slot(marker, text, edges, moved[index]), marker) for index, marker in markers]
        slots += placed
        # Same slot = same gap between two lines: top one first, column by column.
        slots.sort(key=lambda s: (s[0], _column_of(s[1].bbox.x0, edges), s[1].bbox.y0))
    else:
        # Inline markers keep the stream's order; a title opens its gap's last notice.
        slots = [(moved[index], marker) for index, marker in markers]
        for index, title in sorted(placed, key=lambda s: (s[0], s[1].bbox.y0)):
            at = next((k for k, slot in enumerate(slots) if slot[0] >= index), len(slots))
            while at < len(slots) and slots[at][0] == index and not _is_open(slots[at][1], profile):
                at += 1
            slots.insert(at, (index, title))
    out: list[TextSpan] = []
    pos = 0
    for index, item in slots:
        out.extend(text[pos:index])
        pos = max(pos, index)
        out.append(item)
    out.extend(text[pos:])
    return out


def _slot(marker: TextSpan, lines: list[TextSpan], edges: list[float], default: int) -> int:
    """Index of the line that follows the marker in its own column."""
    target = _column_of(marker.bbox.x0, edges)
    column = [i for i, line in enumerate(lines) if _column_of(line.bbox.x0, edges) == target]
    if not column:
        return default
    middle = (marker.bbox.y0 + marker.bbox.y1) / 2
    below = [i for i in column if (lines[i].bbox.y0 + lines[i].bbox.y1) / 2 > middle]
    if below:
        return min(below, key=lambda i: (lines[i].bbox.y0, i))
    return max(column, key=lambda i: lines[i].bbox.y1) + 1


def _tables_as_markdown(
    page: pymupdf.Page,
    lines: list[TextSpan],
    markers: list[tuple[int, TextSpan]],
    profile: StyleProfile,
) -> tuple[list[TextSpan], list[tuple[int, TextSpan]]]:
    """Replace the lines inside each detected table with its markdown."""
    replaced: dict[int, TextSpan | None] = {}
    for table in page.find_tables():
        bbox = pymupdf.Rect(table.bbox)
        inside = [
            i
            for i, line in enumerate(lines)
            if i not in replaced and (line.bbox.tl + line.bbox.br) / 2 in bbox
        ]
        markdown = table.to_markdown().strip()
        if not inside or not markdown or any(lines[i].header_level for i in inside):
            continue
        if profile.table_exclude_pattern and profile.table_exclude_pattern.search(markdown):
            markdown = ""
        replaced.update(dict.fromkeys(inside))
        if markdown:
            replaced[inside[0]] = replace(
                lines[inside[0]], text=markdown, bbox=bbox, font="__table__", is_bold=False
            )
    if not replaced:
        return lines, markers
    kept: list[TextSpan] = []
    moved: list[int] = []  # old index -> new index
    for i, line in enumerate(lines):
        moved.append(len(kept))
        new = replaced.get(i, line)
        if new is not None:
            kept.append(new)
    moved.append(len(kept))
    return kept, [(moved[index], marker) for index, marker in markers]


_SOFT_BREAK = re.compile(r"(?<=[a-záéíóúñü])[-\xad]\s*\n\s*(?=[a-záéíóúñü])")


def join_hyphenated(text: str) -> str:
    """Undo line-end hyphenation of narrow columns ("inscrip-\\nción")."""
    return _SOFT_BREAK.sub("", text)
