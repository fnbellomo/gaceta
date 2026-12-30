"""Adapter that sends rendered page images straight to Gemini and asks for markdown.

This is the "quality ceiling" reference candidate from the plan, not a proposed
production PDF->MD step - at backfill scale (~75k editions) a per-page VLM call is the
option explicitly ruled out as the primary pipeline. Cost is reported in raw token
counts (input/output), not dollars: exact current Gemini pricing wasn't verified against
the live pricing page, so multiply by the prevailing rate for the model in use rather
than trusting a hardcoded $/token constant that will drift.
"""

from __future__ import annotations

import os
import time
from pathlib import Path

import pymupdf
from google import genai
from google.genai import types

from pdf2md_eval.cost_log import record_usage

from .base import AdapterResult

_MODEL = "gemini-3.6-flash"
_RENDER_DPI = 200

_PROMPT = """\
Transcribe the following page(s) of an Argentine government gazette (Boletin Oficial) \
into clean Markdown. Rules:
- Preserve reading order exactly, including multi-column layouts (read top-to-bottom \
within each column, left column before right column).
- Render section/entity headers as Markdown headers (##, ###) matching their visual \
hierarchy (size/boldness).
- Preserve tables as Markdown tables when the source has a real tabular grid; do not \
invent tables for key-value paragraphs (e.g. "OBJETO: ...", "IMPORTE: ...") - keep those \
as plain text lines.
- Do not transcribe running headers/footers (bulletin name, page number, date banner) or \
any advertisement banners.
- Do not invent or omit content.
- Output only the Markdown, no commentary.
"""


def _uses_vertex() -> bool:
    return os.environ.get("GOOGLE_GENAI_USE_VERTEXAI", "").lower() in ("true", "1")


def _load_api_key() -> str:
    if key := os.environ.get("GEMINI_API_KEY"):
        return key
    # 4 parents: adapters -> pdf2md_eval -> eval -> gaceta/ (eval/ now lives inside
    # gaceta/, see MEMORY.md for the reorg - previously this reached the repo root
    # and appended "gaceta" to get here).
    env_path = Path(__file__).parent.parent.parent.parent / ".env"
    for line in env_path.read_text().splitlines():
        if line.startswith("GEMINI_API_KEY="):
            return line.split("=", 1)[1].strip()
    raise RuntimeError(f"GEMINI_API_KEY not found in environment or {env_path}")


def _build_client() -> genai.Client:
    if _uses_vertex():
        # vertexai=True, project/location/credentials all resolved by google-genai
        # itself from GOOGLE_CLOUD_PROJECT / GOOGLE_CLOUD_LOCATION / Application
        # Default Credentials - same convention gaceta.extraction.models follows.
        return genai.Client(vertexai=True)
    return genai.Client(api_key=_load_api_key())


def _render_page_images(pdf_path: Path, pages: list[int]) -> list[bytes]:
    doc = pymupdf.open(pdf_path)
    zoom = _RENDER_DPI / 72
    matrix = pymupdf.Matrix(zoom, zoom)
    images = []
    for page_num in pages:
        pixmap = doc[page_num].get_pixmap(matrix=matrix)
        images.append(pixmap.tobytes("png"))
    return images


class GeminiVlmAdapter:
    name = "gemini_vlm"

    def __init__(self) -> None:
        self._client = _build_client()

    def convert(self, pdf_path: Path, pages: list[int]) -> AdapterResult:
        images = _render_page_images(pdf_path, pages)
        parts = [types.Part.from_bytes(data=img, mime_type="image/png") for img in images]

        start = time.monotonic()
        response = self._client.models.generate_content(
            model=_MODEL,
            contents=[*parts, _PROMPT],
        )
        latency_s = time.monotonic() - start

        usage = response.usage_metadata
        input_tokens = usage.prompt_token_count if usage else None
        output_tokens = usage.candidates_token_count if usage else None
        # Count thinking tokens toward output for cost estimates when present.
        thoughts = getattr(usage, "thoughts_token_count", None) if usage else None
        billed_output = (output_tokens or 0) + (thoughts or 0)
        record_usage(
            model=_MODEL,
            operation="gemini_vlm.convert",
            input_tokens=input_tokens,
            output_tokens=billed_output,
            page_id=pdf_path.name,
            extra={"pages": pages, "latency_s": round(latency_s, 3), "thoughts_tokens": thoughts},
        )
        return AdapterResult(
            markdown=response.text or "",
            latency_s=latency_s,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
        )
