"""Text of the PDF that ended up in no item.

Item counts do not show a lost notice: GBA oficial dropped every TRANSFERENCIAS
notice (~25 a day) and Córdoba legislación its first act, with counts inside
the usual band. This compares the PDF text with the items, run by run.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

import pymupdf

from gaceta.parser.profile import StyleProfile
from gaceta.parser.schemas import Item
from gaceta.parser.types import TextSpan

# Shorter runs are too common to say where they came from.
_NEUTRAL_CHARS = 12
# About one short notice. Below this it is furniture or a page index.
MIN_RUN_CHARS = 350

_NOT_TEXT = re.compile(r"<br>|[\W_]+")


@dataclass
class LostRun:
    """Consecutive text of one page missing from the items."""

    page: int
    chars: int
    sample: str


@dataclass
class Coverage:
    total_chars: int
    lost_runs: list[LostRun]

    @property
    def lost_chars(self) -> int:
        return sum(run.chars for run in self.lost_runs)

    @property
    def pct_lost(self) -> float:
        return 100.0 * self.lost_chars / self.total_chars if self.total_chars else 0.0


def _squash(text: str) -> str:
    return _NOT_TEXT.sub("", text).lower()


def measure_coverage(
    pdf: Path,
    items: list[Item],
    profile: StyleProfile,
    pages: Iterable[int] | None = None,
    ignore: re.Pattern[str] | None = None,
    ignore_page: re.Pattern[str] | None = None,
) -> Coverage:
    """Runs of at least MIN_RUN_CHARS that are in the PDF and in no item.

    Margins and span_filter apply first: what the profile drops on purpose
    is not a loss. ``ignore`` is for lines that never belong to a notice,
    ``ignore_page`` for whole pages (matched against the page text).
    """
    captured = _squash(
        " ".join(
            " ".join((i.part, i.subpart or "", i.entity, i.body, i.final_line)) for i in items
        )
    )
    total = 0
    runs: list[LostRun] = []
    with pymupdf.open(pdf) as doc:
        for number in pages if pages is not None else range(doc.page_count):
            if ignore_page is not None and ignore_page.search(doc[number].get_text()):
                continue
            chars = 0
            sample = ""
            for text in _page_spans(doc[number], number, profile):
                plain = _squash(text)
                total += len(plain)
                if len(plain) < _NEUTRAL_CHARS or (ignore and ignore.search(text)):
                    continue
                if plain not in captured:
                    sample = sample or text.strip()[:80]
                    chars += len(plain)
                    continue
                if chars >= MIN_RUN_CHARS:
                    runs.append(LostRun(number, chars, sample))
                chars, sample = 0, ""
            if chars >= MIN_RUN_CHARS:
                runs.append(LostRun(number, chars, sample))
    return Coverage(total, runs)


def _page_spans(page: pymupdf.Page, number: int, profile: StyleProfile) -> Iterable[str]:
    margins = profile.margins_for_page(number)
    clip = page.rect + (margins.left, margins.top, -margins.right, -margins.bottom)
    for block in page.get_text("dict", flags=pymupdf.TEXTFLAGS_TEXT)["blocks"]:
        for line in block.get("lines", []):
            for raw in line["spans"]:
                bbox = pymupdf.Rect(raw["bbox"])
                if (bbox.tl + bbox.br) / 2 not in clip:
                    continue
                span = TextSpan(
                    font=raw["font"],
                    size=raw["size"],
                    color=raw["color"],
                    text=raw["text"],
                    ascender=raw["ascender"],
                    descender=raw["descender"],
                    origin=raw["origin"],
                    bbox=bbox,
                )
                if not profile.span_filter(span, number):
                    yield raw["text"]
