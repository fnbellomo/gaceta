"""Adapter for pymupdf4llm - a generic markdown extractor built on the same PyMuPDF
engine gaceta uses, but without gaceta's calibrated StyleProfile/ItemSplitter. Serves
as a sanity check for how much value the custom StyleProfile + header state machine
actually adds over a generic layout-aware extractor on the same underlying library.
"""

from __future__ import annotations

import time
from pathlib import Path

import pymupdf4llm

from .base import AdapterResult


class PyMuPdf4LlmAdapter:
    name = "pymupdf4llm"

    def convert(self, pdf_path: Path, pages: list[int]) -> AdapterResult:
        start = time.monotonic()
        markdown = pymupdf4llm.to_markdown(str(pdf_path), pages=pages)
        latency_s = time.monotonic() - start
        return AdapterResult(markdown=markdown, latency_s=latency_s, cost_usd=0.0)
