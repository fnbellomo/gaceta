from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import pymupdf  # type: ignore


@dataclass
class TextSpan:
    font: str
    size: float
    color: int
    text: str
    ascender: float
    descender: float
    origin: tuple[float, float]
    bbox: pymupdf.Rect
    header_level: int | None = None
    is_bold: bool = False
    is_italic: bool = False
    is_monospace: bool = False
    uri: str | None = None
    align: Literal["left", "center", "right", "justify"] = "left"

    @property
    def style_key(self) -> tuple[str, float, int]:
        """Canonical key for grouping by visual style (used in render_colors)."""
        return (self.font, round(self.size, 1), self.color)

    def same_style(self, other: TextSpan) -> bool:
        return (
            self.font == other.font
            and self.size == other.size
            and self.color == other.color
            and self.is_bold == other.is_bold
            and self.is_italic == other.is_italic
            and self.is_monospace == other.is_monospace
        )


@dataclass
class TextParagraph:
    bbox: pymupdf.Rect
    spans: list[TextSpan]


@dataclass
class Block:
    bbox: pymupdf.Rect
    paragraphs: list[TextParagraph]
    order: int = 0
