"""
GacetaParser — the single public class for parsing Boletín Oficial PDFs.
inspect_styles — standalone helper for building a StyleProfile from scratch.
"""

from __future__ import annotations

import colorsys
import hashlib
import io
from pathlib import Path

import pymupdf  # type: ignore
from PIL import Image, ImageDraw

from ._extract import iter_pages
from ._merge import MergingConfig
from ._split import ItemSplitter
from ._stream import iter_stream_pages
from .profile import StyleProfile
from .schemas import Item
from .types import Block, TextSpan


class GacetaParser:
    """
    Parse Argentine government PDF bulletins into structured Items.

    Usage::

        from gaceta.parser import GacetaParser, StyleProfile, HeaderStyle, PageMargins

        profile = StyleProfile(
            headers={
                2: HeaderStyle(font="HelveticaNeueLTStd-BdCn", size=24, color=0),
                3: HeaderStyle(font="HelveticaNeueLTStd-BdCn", size=28, color=35279),
                4: HeaderStyle(font="HelveticaNeueLTStd-Bd", size=14, color=0),
            },
            page_margins=PageMargins(top=45, bottom=40),
            span_filter=lambda span, _: span.color == 16777215,
            h3_as_h2_patterns=["PARTIDOS POLÍTICOS", "PREADJUDICACIONES"],
        )
        parser = GacetaParser(profile)

        # 1. Explore styles (before you have a profile)
        df = inspect_styles("boletin.pdf", pages=[0, 1])

        # 2. Debug: see which spans match the profile
        images = parser.render_bbox("boletin.pdf", pages=[0, 1])

        # 3. Production: extract structured Items
        items = parser.split("boletin.pdf")
    """

    def __init__(
        self,
        profile: StyleProfile,
        merging_config: MergingConfig = MergingConfig(),
    ) -> None:
        self._profile = profile
        self._config = merging_config

    def split(
        self,
        pdf: str | Path,
        pages: list[int] | None = None,
    ) -> list[Item]:
        """Split the PDF into a flat list of structured Item objects."""
        splitter = ItemSplitter(self._profile)
        if self._profile.reading_order == "stream":
            for page_num, blocks in iter_stream_pages(pdf, pages, self._profile):
                splitter.feed_page(page_num, blocks)
            return splitter.finish()
        for page, _clip, blocks in iter_pages(
            pdf, pages, self._profile, self._config, classify=True
        ):
            splitter.feed_page(page.number, blocks)
        return splitter.finish()

    def render_bbox(
        self,
        pdf: str | Path,
        pages: list[int] | None = None,
        scale: float = 2.0,
    ) -> list[Image.Image]:
        """
        Render each page with spans color-coded by their (font, size, color) signature.

        Each unique visual style gets a distinct semi-transparent color. Spans that
        already match the current profile get an additional thick border:
        H2=red, H3=orange, H4=green, with a level label above them.

        Returns one PIL Image per page. Useful for visually validating the profile.
        """
        result: list[Image.Image] = []
        for page, _clip, blocks in iter_pages(
            pdf, pages, self._profile, self._config, classify=False
        ):
            result.append(_render_page_bbox(page, blocks, self._profile, scale))
        return result


# ─── inspect_styles ───────────────────────────────────────────────────────────


def inspect_styles(pdf: str | Path, pages: list[int] | None = None):  # -> pd.DataFrame
    """
    Scan a PDF and return a DataFrame summarising every unique text style.

    One row per (font, size, color) combination, with:
      - span_count   number of spans using this style — low count suggests a header
      - page_count   number of distinct sampled pages this style appears on — a
                      style seen on only 1 page is often a one-off cover/masthead
                      element rather than a genuine recurring header level
      - total_area   total bbox area in PDF points² — large means visually prominent
      - avg_width    average span width — wide spans tend to be section titles
      - hex_color    color as #RRGGBB for quick visual identification
      - example      first text seen with this style

    Sorted by size descending so the most prominent styles appear first.

    This is a standalone function — no StyleProfile needed. Call it before
    creating a GacetaParser to identify which font/size/color values to put
    in the profile headers dict.
    """
    import pandas as pd

    with pymupdf.open(pdf) as doc:
        if pages is None:
            pages = list(range(doc.page_count))

        # (font, size_rounded, color) → running aggregates
        stats: dict[tuple[str, float, int], dict] = {}

        for page_num in pages:
            page = doc[page_num]
            for block in page.get_text("dict")["blocks"]:
                if block["type"] != 0:
                    continue
                for line in block["lines"]:
                    for span in line["spans"]:
                        key = (span["font"], round(span["size"], 1), span["color"])
                        bbox = pymupdf.Rect(span["bbox"])
                        area = bbox.width * bbox.height

                        if key not in stats:
                            stats[key] = {
                                "span_count": 0,
                                "total_area": 0.0,
                                "total_width": 0.0,
                                "pages": set(),
                                "example": span["text"].strip()[:60],
                            }
                        stats[key]["span_count"] += 1
                        stats[key]["total_area"] += area
                        stats[key]["total_width"] += bbox.width
                        stats[key]["pages"].add(page_num)

    rows = []
    for (font, size, color), s in stats.items():
        count = s["span_count"]
        rows.append({
            "font": font,
            "size": size,
            "color": color,
            "hex_color": f"#{color:06x}",
            "span_count": count,
            "page_count": len(s["pages"]),
            "total_area": round(s["total_area"]),
            "avg_width": round(s["total_width"] / count, 1),
            "example": s["example"],
        })

    return (
        pd.DataFrame(rows)
        .sort_values("size", ascending=False)
        .reset_index(drop=True)
    )


# ─── Rendering helpers ────────────────────────────────────────────────────────

_HEADER_COLORS: dict[int, tuple[int, int, int]] = {
    2: (220, 50, 50),    # red
    3: (220, 140, 50),   # orange
    4: (50, 180, 50),    # green
}


def _stable_color(key: tuple[str, float, int]) -> tuple[int, int, int, int]:
    """Deterministic RGBA from a style key — same key always gets the same color."""
    digest = int(hashlib.md5(str(key).encode()).hexdigest()[:8], 16)
    hue = (digest % 360) / 360.0
    r, g, b = colorsys.hsv_to_rgb(hue, 0.7, 0.9)
    return (int(r * 255), int(g * 255), int(b * 255), 80)


def _render_page_bbox(
    page: pymupdf.Page,
    blocks: list[Block],
    profile: StyleProfile,
    scale: float,
) -> Image.Image:
    pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale))
    base = Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGBA")

    all_spans: list[TextSpan] = [
        span
        for block in blocks
        for paragraph in block.paragraphs
        for span in paragraph.spans
    ]

    style_colors = {span.style_key: _stable_color(span.style_key) for span in all_spans}

    overlay = Image.new("RGBA", base.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    for span in all_spans:
        x0 = int(span.bbox.x0 * scale)
        y0 = int(span.bbox.y0 * scale)
        x1 = int(span.bbox.x1 * scale)
        y1 = int(span.bbox.y1 * scale)

        fill = style_colors[span.style_key]
        border = fill[:3] + (200,)
        draw.rectangle([x0, y0, x1, y1], fill=fill, outline=border, width=1)

        level = profile.header_level_for(span.font, span.size, span.color)
        if level is not None and level in _HEADER_COLORS:
            hc = _HEADER_COLORS[level]
            draw.rectangle([x0, y0, x1, y1], outline=hc, width=3)
            label_y = max(0, y0 - 12)
            draw.text((x0, label_y), f"H{level}", fill=hc)

    return Image.alpha_composite(base, overlay).convert("RGB")
