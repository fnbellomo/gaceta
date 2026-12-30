"""Cell-level table comparison.

Character error rate on linear text can't tell a genuine transcription error apart
from a table whose rows/columns got reordered or merged - both look like "some
characters differ" to CER. This module parses a table (HTML <table> tags, as MinerU
emits, or Markdown pipe-tables, as Docling/Gemini/pymupdf4llm emit) into a grid of
cell strings and compares cell-by-cell against a hand-built reference grid.
"""

from __future__ import annotations

import re
from io import StringIO

import pandas as pd

_MD_ROW_RE = re.compile(r"^\s*\|(.+)\|\s*$")
_MD_SEP_RE = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")


def _parse_html_table(text: str) -> list[list[str]]:
    # header=None: MinerU emits bare <tr><td> grids without <th>/<thead>, and
    # pandas would otherwise invent a 0/1/... header row that shifts all cells.
    tables = pd.read_html(StringIO(text), header=None)
    if not tables:
        return []
    df = tables[0]
    return [[str(c).strip() for c in row] for row in df.itertuples(index=False)]


def _parse_markdown_table(text: str) -> list[list[str]]:
    rows = []
    for line in text.splitlines():
        if _MD_SEP_RE.match(line):
            continue
        m = _MD_ROW_RE.match(line)
        if not m:
            continue
        cells = [c.strip() for c in m.group(1).split("|")]
        rows.append(cells)
    return rows


def parse_table(text: str) -> list[list[str]]:
    """Parse the first table found in `text` - HTML or Markdown pipe-syntax."""
    if "<table" in text.lower():
        return _parse_html_table(text)
    return _parse_markdown_table(text)


def cell_accuracy(reference: list[list[str]], hypothesis: list[list[str]]) -> float:
    """Fraction of reference cells with an exact-match counterpart at the same
    (row, col) position in hypothesis. 0.0 if reference is empty."""
    ref_cells = {
        (r, c): v.strip() for r, row in enumerate(reference) for c, v in enumerate(row)
    }
    if not ref_cells:
        return 0.0
    hyp_cells = {
        (r, c): v.strip() for r, row in enumerate(hypothesis) for c, v in enumerate(row)
    }
    matches = sum(1 for pos, val in ref_cells.items() if hyp_cells.get(pos) == val)
    return matches / len(ref_cells)
