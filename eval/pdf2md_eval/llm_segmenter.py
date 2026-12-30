"""Cheap-LLM entity-boundary classifier - alternative to heading_filter.py's
markdown-heading heuristic.

heading_filter.py only works when MinerU emits a usable markdown heading hierarchy.
It fails outright on judicial-edict pages (results/fase1_5_heading_filter.md:
gba-judicial-citacion-1, cordoba-judiciales-concurso-1/sucesion-1 - MinerU emits 0-1
headings where there are 4-9 real items) because there is no heading structure to
filter in the first place. This module asks a cheap Gemini model to read the raw
text directly and return verbatim substrings marking where each entity starts,
sidestepping the "which heading is real" question entirely.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from pydantic import BaseModel
from pydantic_ai import Agent
from pydantic_ai.models.google import GoogleModel
from pydantic_ai.providers.google import GoogleProvider

from .cost_log import record_usage

_MODEL = "gemini-3.5-flash-lite"  # priced in cost_log.py

_SYSTEM_PROMPT = """\
Sos un clasificador que identifica los limites de "items" (avisos, edictos, decretos, \
licitaciones - cada uno una entidad distinta) dentro del texto Markdown de una pagina \
del Boletin Oficial argentino, convertido por una herramienta OCR/PDF generica \
(MinerU). El markdown puede tener headings poco confiables (rotulos internos \
promovidos a heading, o directamente ningun heading).

Tarea: devolve la lista de textos que marcan el INICIO de cada item distinto, en el \
orden en que aparecen en el texto.

Reglas:
- Cada texto en la lista debe ser una copia EXACTA (verbatim) de una substring que \
  existe en el markdown de entrada - no parafrasees, no corrijas errores de OCR, \
  copia el texto tal cual aparece. Va a usarse para ubicar la posicion con una \
  busqueda de substring exacta - si no matchea caracter por caracter, se descarta.
- Un item nuevo empieza donde empieza una entidad/aviso/decreto/edicto distinto, NO \
  en cada heading tecnico, numero de expediente/decreto, o rotulo de formulario.
- Si la pagina es un solo item (un solo aviso largo, sin mas de una entidad), devolve \
  una lista con un unico marker: el inicio del texto real (no un heading de seccion).
- Si no podes identificar limites claros de ningun tipo, devolve una lista vacia.
"""


class SegmentationResult(BaseModel):
    entity_markers: list[str]


def _build_model(model_name: str = _MODEL) -> GoogleModel:
    """Mirrors gaceta.extraction.models Vertex/AI-Studio switch -
    kept local to bo (not imported from gaceta, which treats it as a private helper).
    """
    if os.environ.get("GOOGLE_GENAI_USE_VERTEXAI", "").lower() in ("true", "1"):
        location = os.environ.get("GOOGLE_CLOUD_LOCATION") or "global"
        return GoogleModel(model_name, provider=GoogleProvider(vertexai=True, location=location))
    return GoogleModel(model_name, provider=GoogleProvider())


def _build_agent(model_name: str = _MODEL) -> Agent[None, SegmentationResult]:
    return Agent(
        _build_model(model_name),
        output_type=SegmentationResult,
        instructions=_SYSTEM_PROMPT,
    )


@dataclass(frozen=True)
class LlmSegmentedItem:
    marker: str
    char_offset: int
    body: str


def build_segments(markdown: str, entity_markers: list[str]) -> list[LlmSegmentedItem]:
    """Pure function: locate each marker in markdown (in order) and slice into items.

    Markers that can't be found verbatim are dropped, not raised - the LLM sometimes
    paraphrases despite instructions; count that as a miss for that marker, not a
    crash for the whole page. No I/O, fully unit-testable.
    """
    located: list[tuple[str, int]] = []
    search_from = 0
    for marker in entity_markers:
        idx = markdown.find(marker, search_from)
        if idx == -1:
            idx = markdown.find(marker)  # retry from the start, in case order was off
        if idx == -1:
            continue
        located.append((marker, idx))
        search_from = idx + 1

    located.sort(key=lambda pair: pair[1])
    items = []
    for i, (marker, offset) in enumerate(located):
        end = located[i + 1][1] if i + 1 < len(located) else len(markdown)
        items.append(LlmSegmentedItem(marker=marker, char_offset=offset, body=markdown[offset:end]))
    return items


async def segment_llm(
    markdown: str, page_id: str | None = None, model_name: str = _MODEL
) -> list[LlmSegmentedItem]:
    """Call the cheap classifier and segment. Logs cost via cost_log.record_usage()."""
    agent = _build_agent(model_name)
    run = await agent.run(markdown)

    # pydantic-ai 1.89.0's RunResult.usage() returns a RunUsage with
    # input_tokens/output_tokens (confirmed against the installed version - see
    # pydantic_ai.usage.RunUsage). Fall back to None/None (cost_log treats missing
    # tokens as 0) rather than guessing at other field names if this ever changes.
    input_tokens = output_tokens = None
    try:
        usage = run.usage()
        input_tokens = getattr(usage, "input_tokens", None)
        output_tokens = getattr(usage, "output_tokens", None)
    except Exception:  # noqa: BLE001 - cost tracking must never break the actual measurement
        pass

    record_usage(
        model=model_name,
        operation="llm_segmenter.segment",
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        page_id=page_id,
    )

    return build_segments(markdown, run.output.entity_markers)


async def count_items_llm(markdown: str, page_id: str | None = None, model_name: str = _MODEL) -> int:
    return len(await segment_llm(markdown, page_id=page_id, model_name=model_name))
