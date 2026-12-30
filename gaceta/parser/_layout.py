"""
Multi-column layout detection.

column_boxes() is Copyright 2024 Artifex Software, Inc., License GNU AGPL 3.0.
Adapted verbatim from boletin/boletin/pdf_parser/multi_column.py.

AreaBasedLayoutDetector is adapted from boletin/boletin/pdf_parser/layout.py.
"""

from __future__ import annotations

import string
from collections import defaultdict
from dataclasses import dataclass

import pymupdf  # type: ignore

from .types import Block


# ─── column_boxes ─────────────────────────────────────────────────────────────

pymupdf.TOOLS.unset_quad_corrections(True)


def column_boxes(
    page: pymupdf.Page,
    *,
    footer_margin: float = 50,
    header_margin: float = 50,
    no_image_text: bool = True,
    textpage: pymupdf.TextPage | None = None,
    paths: list | None = None,
    avoid: list | None = None,
    dividers: list[pymupdf.Rect] | None = None,
    ignore_images: bool = False,
) -> list[pymupdf.Rect]:
    """Determine bboxes which wrap a column on the page."""

    WHITE = set(string.whitespace)

    def is_white(text: str) -> bool:
        return WHITE.issuperset(text)

    def in_bbox(bb: pymupdf.Rect, bboxes: list) -> int:
        for i, bbox in enumerate(bboxes, start=1):
            if bb in bbox:
                return i
        return 0

    def in_bbox_using_cache(
        bb: pymupdf.Rect, bboxes: list, cache: dict
    ) -> int:
        cache_key = f"{id(bb)}_{id(bboxes)}"
        cached = cache.get(cache_key)
        if cached is not None:
            return cached
        index = 0
        for i, bbox in enumerate(bboxes, start=1):
            if bb in bbox:
                index = i
                break
        cache[cache_key] = index
        return index

    def intersects_bboxes(bb: pymupdf.Rect, bboxes: list) -> bool:
        for bbox in bboxes:
            if not (bb & bbox).is_valid:
                return True
        return False

    def can_extend(
        temp: pymupdf.Rect,
        bb: pymupdf.Rect,
        bboxlist: list,
        vert_bboxes: list,
    ) -> bool:
        for b in bboxlist:
            if not intersects_bboxes(temp, vert_bboxes) and (
                b is None or b == bb or (temp & b).is_empty
            ):
                continue
            return False
        if dividers:
            for div in dividers:
                if min(temp.y0, bb.y0) < div.y0 < max(temp.y1, bb.y1):
                    return False
        return True

    def clean_nblocks(nblocks: list) -> list:
        blen = len(nblocks)
        if blen < 2:
            return nblocks
        for i in range(blen - 1, 0, -1):
            if nblocks[i] == nblocks[i - 1]:
                del nblocks[i]
        if not nblocks:
            return nblocks
        y1 = nblocks[0].y1
        i0 = 0
        i1 = -1
        for i in range(1, len(nblocks)):
            b1 = nblocks[i]
            if abs(b1.y1 - y1) > 3:
                if i1 > i0:
                    nblocks[i0 : i1 + 1] = sorted(nblocks[i0 : i1 + 1], key=lambda b: b.x0)
                y1 = b1.y1
                i0 = i
            i1 = i
        if i1 > i0:
            nblocks[i0 : i1 + 1] = sorted(nblocks[i0 : i1 + 1], key=lambda b: b.x0)
        return nblocks

    def join_rects_phase2(bboxes: list) -> list:
        prects = bboxes[:]
        for i in range(len(prects)):
            b = prects[i]
            x0 = min(bb.x0 for bb in prects if abs(bb.x0 - b.x0) <= 3)
            x1 = max(bb.x1 for bb in prects if abs(bb.x1 - b.x1) <= 3)
            b.x0 = x0
            b.x1 = x1
            prects[i] = b
        prects.sort(key=lambda b: (b.x0, b.y0))
        new_rects = [prects[0]]
        for r in prects[1:]:
            r0 = new_rects[-1]
            if (
                abs(r.x0 - r0.x0) <= 3
                and abs(r.x1 - r0.x1) <= 3
                and abs(r0.y1 - r.y0) <= 10
            ):
                r0 |= r
                new_rects[-1] = r0
                continue
            new_rects.append(r)
        return new_rects

    def join_rects_phase3(
        bboxes: list, path_rects: list, cache: dict
    ) -> list:
        prects = bboxes[:]
        new_rects: list = []
        while prects:
            prect0 = prects[0]
            repeat = True
            while repeat:
                repeat = False
                for i in range(len(prects) - 1, 0, -1):
                    prect1 = prects[i]
                    if prect1.x0 > prect0.x1 or prect1.x1 < prect0.x0:
                        continue
                    if in_bbox_using_cache(
                        prect0, path_rects, cache
                    ) != in_bbox_using_cache(prect1, path_rects, cache):
                        continue
                    temp = prect0 | prect1
                    test = set(
                        [tuple(b) for b in prects + new_rects if b.intersects(temp)]
                    )
                    if test == {tuple(prect0), tuple(prect1)}:
                        prect0 |= prect1
                        prects[0] = prect0
                        del prects[i]
                        repeat = True
            new_rects.append(prect0)
            del prects[0]

        sort_rects = []
        for box in new_rects:
            in_bbox(box, path_rects)
            left_rects = sorted(
                [
                    r
                    for r in new_rects
                    if r.x1 < box.x0
                    and (box.y0 <= r.y0 <= box.y1 or box.y0 <= r.y1 <= box.y1)
                ],
                key=lambda r: r.x1,
            )
            key = (left_rects[-1].y0, box.x0) if left_rects else (box.y0, box.x0)
            sort_rects.append((box, key))
        sort_rects.sort(key=lambda sr: sr[1])
        return [sr[0] for sr in sort_rects]

    clip = +page.rect
    clip.y1 -= footer_margin
    clip.y0 += header_margin

    if paths is None:
        paths = [
            p
            for p in page.get_drawings()
            if p["rect"].width < clip.width and p["rect"].height < clip.height
        ]

    if textpage is None:
        textpage = page.get_textpage(clip=clip, flags=pymupdf.TEXT_ACCURATE_BBOXES)

    bboxes: list = []
    if dividers:
        bboxes.extend(dividers)

    img_bboxes: list = []
    if avoid is not None:
        img_bboxes.extend(avoid)

    vert_bboxes: list = []
    path_rects: list = []
    for p in paths:
        prect = p["rect"]
        lwidth = 0.5 if (_ := p["width"]) is None else _ * 0.5
        if prect.width == 0:
            prect.x0 -= lwidth
            prect.x1 += lwidth
        if prect.height == 0:
            prect.y0 -= lwidth
            prect.y1 += lwidth
        path_rects.append(prect)

    path_rects.sort(key=lambda b: (b.y0, b.x0))

    if not ignore_images:
        for item in page.get_images():
            img_bboxes.extend(page.get_image_rects(item[0]))

    blocks = textpage.extractDICT()["blocks"]
    for b in blocks:
        bbox = pymupdf.Rect(b["bbox"])
        if no_image_text and in_bbox(bbox, img_bboxes):
            continue
        try:
            line0 = b["lines"][0]
        except IndexError:
            continue
        if abs(1 - line0["dir"][0]) > 1e-3:
            vert_bboxes.append(bbox)
            continue
        srect = pymupdf.EMPTY_RECT()
        for line in b["lines"]:
            lbbox = pymupdf.Rect(line["bbox"])
            text = "".join(s["text"] for s in line["spans"])
            if not is_white(text):
                srect |= lbbox
        bbox = +srect
        if not bbox.is_empty:
            bboxes.append(bbox)

    bboxes.sort(key=lambda k: (in_bbox(k, path_rects), k.y0, k.x0))
    if not bboxes:
        return []

    nblocks = [bboxes[0]]
    bboxes = bboxes[1:]
    cache: dict = {}

    for i, bb in enumerate(bboxes):
        check = False
        for j in range(len(nblocks)):
            nbb = nblocks[j]
            if bb is None or nbb.x1 < bb.x0 or bb.x1 < nbb.x0:
                continue
            if in_bbox_using_cache(nbb, path_rects, cache) != in_bbox_using_cache(
                bb, path_rects, cache
            ):
                continue
            temp = bb | nbb
            check = can_extend(temp, nbb, nblocks, vert_bboxes)
            if check:
                break

        if not check:
            nblocks.append(bb)
            j = len(nblocks) - 1
            temp = nblocks[j]

        check = can_extend(temp, bb, bboxes, vert_bboxes)
        if not check:
            nblocks.append(bb)
        else:
            nblocks[j] = temp
        bboxes[i] = None

    nblocks = clean_nblocks(nblocks)
    if not nblocks:
        return nblocks

    nblocks = join_rects_phase2(nblocks)
    nblocks = join_rects_phase3(nblocks, path_rects, cache)
    return nblocks


# ─── AreaBasedLayoutDetector ──────────────────────────────────────────────────


@dataclass
class AreaBasedLayoutConfig:
    width_grouping_tolerance: float = 10.0
    min_column_area_percentage: float = 0.3
    row_grouping_tolerance: float = 5.0


class AreaBasedLayoutDetector:
    """
    Layout detector for structured documents like government bulletins.

    Groups blocks by width to identify the dominant column width, then assigns
    all blocks to columns based on their center x-coordinate.
    """

    def __init__(self, config: AreaBasedLayoutConfig = AreaBasedLayoutConfig()) -> None:
        self.config = config

    def detect_layout(
        self,
        page: pymupdf.Page,
        blocks: list[Block],
        clip: pymupdf.Rect,
    ) -> list[Block]:
        if not blocks:
            return []
        width_groups = self._group_blocks_by_width(blocks)
        width_areas = self._calculate_width_group_areas(width_groups, clip)
        main_column_width = self._identify_main_column_width(width_areas)
        columns = self._group_blocks_into_columns(blocks, main_column_width)
        return self._order_blocks_in_columns(columns)

    def _group_blocks_by_width(self, blocks: list[Block]) -> dict[float, list[Block]]:
        width_groups: dict[float, list[Block]] = defaultdict(list)
        for block in blocks:
            width = block.bbox.x1 - block.bbox.x0
            grouped = False
            for group_width in width_groups:
                if abs(width - group_width) <= self.config.width_grouping_tolerance:
                    width_groups[group_width].append(block)
                    grouped = True
                    break
            if not grouped:
                width_groups[width].append(block)
        return dict(width_groups)

    def _calculate_width_group_areas(
        self, width_groups: dict[float, list[Block]], clip: pymupdf.Rect
    ) -> dict[float, float]:
        page_area = clip.width * clip.height
        return {
            w: sum((b.bbox.x1 - b.bbox.x0) * (b.bbox.y1 - b.bbox.y0) for b in bs) / page_area
            for w, bs in width_groups.items()
        }

    def _identify_main_column_width(self, width_areas: dict[float, float]) -> float:
        return max(width_areas, key=lambda w: width_areas[w])

    def _detect_column_left_edges(
        self, blocks: list[Block], main_column_width: float
    ) -> list[float]:
        main_width_blocks = [
            b
            for b in blocks
            if abs((b.bbox.x1 - b.bbox.x0) - main_column_width)
            <= self.config.width_grouping_tolerance
        ]
        x0_groups: dict[float, list[Block]] = defaultdict(list)
        x0_tol = 5.0
        for block in main_width_blocks:
            x0 = block.bbox.x0
            grouped = False
            for gx0 in x0_groups:
                if abs(x0 - gx0) <= x0_tol:
                    x0_groups[gx0].append(block)
                    grouped = True
                    break
            if not grouped:
                x0_groups[x0].append(block)
        return sorted(x0_groups)

    def _group_blocks_into_columns(
        self, blocks: list[Block], main_column_width: float
    ) -> list[list[Block]]:
        left_edges = self._detect_column_left_edges(blocks, main_column_width)
        if not left_edges:
            return [blocks]

        # (x0, x1, block_list) — renamed to avoid shadowing column_boxes function
        col_regions: list[tuple[float, float, list[Block]]] = [
            (edge, edge + main_column_width, []) for edge in left_edges
        ]

        for block in blocks:
            center_x = (block.bbox.x0 + block.bbox.x1) / 2
            assigned = False
            for x0, x1, blk_list in col_regions:
                if x0 <= center_x <= x1:
                    blk_list.append(block)
                    assigned = True
                    break
            if not assigned:
                closest = min(
                    range(len(col_regions)),
                    key=lambda i: abs(center_x - (col_regions[i][0] + col_regions[i][1]) / 2),
                )
                col_regions[closest][2].append(block)

        return [blk_list for _, _, blk_list in col_regions]

    def _order_blocks_in_columns(self, columns: list[list[Block]]) -> list[Block]:
        ordered: list[Block] = []
        current_order = 0
        tol = self.config.row_grouping_tolerance

        for column in columns:
            y_groups: dict[float, list[Block]] = {}
            for block in column:
                y_key = round(block.bbox.y0 / tol) * tol
                if y_key not in y_groups:
                    y_groups[y_key] = []
                y_groups[y_key].append(block)

            for y_key in sorted(y_groups):
                for block in sorted(y_groups[y_key], key=lambda b: b.bbox.x0):
                    block.order = current_order
                    current_order += 1
                    ordered.append(block)

        return ordered
