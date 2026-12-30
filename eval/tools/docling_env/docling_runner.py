"""Standalone runner: convert a page range of a PDF to markdown via Docling.

Deliberately self-contained (no imports from pdf2md_eval) because it runs in its own
uv-managed venv (Python 3.13, pinned separately from the rest of the harness) - Docling's
dependency tree (torch, transformers, easyocr, ...) conflicts with gaceta's typer pin
under Python 3.14, so it's isolated here and invoked via subprocess.

Usage: uv run python docling_runner.py --pdf <path> --from-page N --to-page M
Prints a single JSON object to stdout: {"markdown": str, "latency_s": float}
"""

from __future__ import annotations

import argparse
import json
import time

from docling.document_converter import DocumentConverter


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pdf", required=True)
    parser.add_argument("--from-page", type=int, required=True, help="0-indexed, inclusive")
    parser.add_argument("--to-page", type=int, required=True, help="0-indexed, inclusive")
    args = parser.parse_args()

    # Docling's page_range is 1-indexed and inclusive.
    page_range = (args.from_page + 1, args.to_page + 1)

    start = time.monotonic()
    converter = DocumentConverter()
    result = converter.convert(args.pdf, page_range=page_range)
    markdown = result.document.export_to_markdown()
    latency_s = time.monotonic() - start

    print(json.dumps({"markdown": markdown, "latency_s": latency_s}))


if __name__ == "__main__":
    main()
