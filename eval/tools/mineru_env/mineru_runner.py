"""Standalone runner: convert a page range of a PDF to markdown via MinerU (pipeline backend).

Self-contained (no imports from pdf2md_eval) - lives in its own uv-managed venv
(Python 3.13) isolated from the rest of the harness for the same reason as
docling_runner.py: MinerU's dependency tree (torch, transformers, ...) is heavy and
best kept out of the main harness env.

Usage: uv run python mineru_runner.py --pdf <path> --from-page N --to-page M
Prints a single JSON object to stdout: {"markdown": str, "latency_s": float}
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

_MINERU_BIN = str(Path(sys.executable).parent / "mineru")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pdf", required=True)
    parser.add_argument("--from-page", type=int, required=True, help="0-indexed, inclusive")
    parser.add_argument("--to-page", type=int, required=True, help="0-indexed, inclusive")
    args = parser.parse_args()

    with tempfile.TemporaryDirectory() as tmpdir:
        start = time.monotonic()
        proc = subprocess.run(
            [
                _MINERU_BIN,
                "-p",
                args.pdf,
                "-o",
                tmpdir,
                "-b",
                "pipeline",
                "-s",
                str(args.from_page),
                "-e",
                str(args.to_page),
            ],
            capture_output=True,
            text=True,
        )
        latency_s = time.monotonic() - start

        if proc.returncode != 0:
            print(json.dumps({"error": proc.stderr[-4000:]}))
            return

        md_files = list(Path(tmpdir).rglob("*.md"))
        if not md_files:
            print(json.dumps({"error": f"no .md output found; stderr={proc.stderr[-2000:]}"}))
            return

        markdown = md_files[0].read_text(encoding="utf-8")

    print(json.dumps({"markdown": markdown, "latency_s": latency_s}))


if __name__ == "__main__":
    main()
