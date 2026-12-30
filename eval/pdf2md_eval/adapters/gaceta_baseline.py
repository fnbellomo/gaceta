"""Adapter wrapping the production gaceta parser (PyMuPDF + calibrated StyleProfile)."""

from __future__ import annotations

import time
from pathlib import Path

from gaceta.parser.parser import GacetaParser
from gaceta.parser.profile import StyleProfile
from gaceta.parser.schemas import Item

from .base import AdapterResult


def items_to_markdown(items: list[Item]) -> str:
    """Render Item objects as a flat markdown-ish string (## part / ### entity / body)."""
    blocks = []
    for item in items:
        header_lines = []
        if item.part:
            header_lines.append(f"## {item.part}")
        if item.entity:
            header_lines.append(f"### {item.entity}")
        block = "\n".join(header_lines)
        if block:
            block += "\n\n"
        block += item.body
        blocks.append(block)
    return "\n\n".join(blocks)


class GacetaBaselineAdapter:
    name = "gaceta_baseline"

    def __init__(self, profile: StyleProfile) -> None:
        self._parser = GacetaParser(profile)

    def convert(self, pdf_path: Path, pages: list[int]) -> AdapterResult:
        start = time.monotonic()
        items = self._parser.split(pdf_path, pages=pages)
        latency = time.monotonic() - start
        return AdapterResult(markdown=items_to_markdown(items), latency_s=latency, cost_usd=0.0)
