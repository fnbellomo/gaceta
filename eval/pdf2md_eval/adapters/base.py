"""Common interface every PDF-to-Markdown candidate implements."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


@dataclass
class AdapterResult:
    markdown: str
    latency_s: float
    cost_usd: float = 0.0
    error: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None


class Pdf2MdAdapter(Protocol):
    name: str

    def convert(self, pdf_path: Path, pages: list[int]) -> AdapterResult:
        """Convert the given 0-indexed pages of pdf_path to markdown/plain text."""
        ...
