"""Adapter for MinerU (pipeline backend), run out-of-process in its own Python 3.13 venv.

Isolated for the same reason as DoclingAdapter: heavy ML deps (torch, transformers)
conflict with gaceta's typer pin under Python 3.14. See tools/mineru_env/mineru_runner.py.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from .base import AdapterResult

_MINERU_ENV = Path(__file__).parent.parent.parent / "tools" / "mineru_env"
_MINERU_PYTHON = _MINERU_ENV / ".venv" / "bin" / "python"
_RUNNER_SCRIPT = _MINERU_ENV / "mineru_runner.py"


class MinerUAdapter:
    name = "mineru"

    def convert(self, pdf_path: Path, pages: list[int]) -> AdapterResult:
        from_page, to_page = min(pages), max(pages)
        if list(pages) != list(range(from_page, to_page + 1)):
            raise ValueError("MinerUAdapter requires a contiguous page range")

        proc = subprocess.run(
            [
                str(_MINERU_PYTHON),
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
        if "error" in payload:
            return AdapterResult(markdown="", latency_s=0.0, error=payload["error"])
        return AdapterResult(markdown=payload["markdown"], latency_s=payload["latency_s"])
