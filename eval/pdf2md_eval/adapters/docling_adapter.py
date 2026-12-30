"""Adapter for Docling, run out-of-process in its own Python 3.13 venv.

Docling's dependency tree (torch, transformers, easyocr/rapidocr, ...) conflicts with
gaceta's typer>=0.25.1 pin under Python 3.14, so it lives in tools/docling_env/ as an
independent uv project and is invoked via subprocess - see docling_runner.py there.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from .base import AdapterResult

_DOCLING_ENV = Path(__file__).parent.parent.parent / "tools" / "docling_env"
_DOCLING_PYTHON = _DOCLING_ENV / ".venv" / "bin" / "python"
_RUNNER_SCRIPT = _DOCLING_ENV / "docling_runner.py"


class DoclingAdapter:
    name = "docling"

    def convert(self, pdf_path: Path, pages: list[int]) -> AdapterResult:
        from_page, to_page = min(pages), max(pages)
        if list(pages) != list(range(from_page, to_page + 1)):
            raise ValueError("DoclingAdapter requires a contiguous page range")

        proc = subprocess.run(
            [
                str(_DOCLING_PYTHON),
                str(_RUNNER_SCRIPT),
                "--pdf",
                str(pdf_path),
                "--from-page",
                str(from_page),
                "--to-page",
                str(to_page),
            ],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            return AdapterResult(markdown="", latency_s=0.0, error=proc.stderr[-4000:])

        payload = json.loads(proc.stdout.strip().splitlines()[-1])
        return AdapterResult(markdown=payload["markdown"], latency_s=payload["latency_s"])
