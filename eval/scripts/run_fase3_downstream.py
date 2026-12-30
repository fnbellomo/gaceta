"""Fase 3: does transcription quality (not segmentation) affect downstream extraction?

Fase 1.5 already tested whether a candidate's markdown headings can be auto-segmented
into Items (answer: not naively for MinerU - see fase1_findings.md). This script
isolates a different question: GIVEN the same, already-correctly-bounded item text,
does the source PDF->MD tool's transcription quality change what gaceta's real
PydanticAI extractor agents (build_primera_agent/build_segunda_agent) pull out of it?

Two items, manually bounded by locating known heading text in each candidate's raw
markdown (sidesteps the segmentation question entirely):
  1. Decreto 368/2026 (SECRETARIA DE CULTURA) - designacion, nacion-primera-designacion-1
  2. AHNON S.A. - sociedad, nacion-segunda-sociedad-1

Run: uv run python scripts/run_fase3_downstream.py

NOTE: this script still imports gaceta.extractor.agents and the old
build_primera_agent / build_segunda_agent / build_tercera_agent helpers.
That package was replaced by gaceta.extraction (build_agent per item type).
The script does not run against the current tree.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import gaceta.extractor.agents as gaceta_agents
from gaceta.parser.schemas import Item
from gaceta.sources.nacion import PRIMERA, SEGUNDA, TERCERA

from pdf2md_eval.adapters.docling_adapter import DoclingAdapter
from pdf2md_eval.adapters.gaceta_baseline import GacetaBaselineAdapter
from pdf2md_eval.adapters.gemini_vlm_adapter import GeminiVlmAdapter
from pdf2md_eval.adapters.mineru_adapter import MinerUAdapter
from pdf2md_eval.adapters.pymupdf4llm_adapter import PyMuPdf4LlmAdapter
from pdf2md_eval.corpus import NACION_DATA

# gaceta.extractor.agents hardcodes gemini-2.0-flash, which is not available on this
# Vertex project (404). Point it at gemini-3.6-flash (same model GeminiVlmAdapter uses
# on Vertex with GOOGLE_CLOUD_LOCATION=global) without editing gaceta's own source -
# this is a harness-side override, not a change to production code.
gaceta_agents._MODEL = "gemini-3.6-flash"
build_primera_agent = gaceta_agents.build_primera_agent
build_segunda_agent = gaceta_agents.build_segunda_agent
build_tercera_agent = gaceta_agents.build_tercera_agent

RESULTS_DIR = Path(__file__).parent.parent / "pdf2md_eval" / "results"

CANDIDATES = {
    "docling": DoclingAdapter(),
    "mineru": MinerUAdapter(),
    "pymupdf4llm": PyMuPdf4LlmAdapter(),
    "gemini_vlm": GeminiVlmAdapter(),
}

PROFILES = {"primera": PRIMERA, "segunda": SEGUNDA, "tercera": TERCERA}


def slice_between(text: str, start_marker: str, end_marker: str | None) -> str:
    # MinerU emits non-breaking spaces (\xa0) inside entity names ("AHNON\xa0S.A.");
    # normalize to regular spaces for the search. Same-length replacement, so indices
    # found in the normalized copy stay valid for slicing the original text.
    haystack = text.upper().replace("\xa0", " ")
    start = haystack.find(start_marker.upper())
    if start == -1:
        raise ValueError(f"start marker {start_marker!r} not found")
    if end_marker is None:
        return text[start:].strip()
    end = haystack.find(end_marker.upper(), start + len(start_marker))
    if end == -1:
        raise ValueError(f"end marker {end_marker!r} not found after start")
    return text[start:end].strip()


def strip_leading_heading_line(entity: str, body: str) -> str:
    lines = body.split("\n")
    if not lines:
        return body
    first_line_normalized = lines[0].upper().replace("\xa0", " ")
    if entity.upper() in first_line_normalized and len(lines[0]) < len(entity) + 10:
        return "\n".join(lines[1:]).strip()
    return body


async def main() -> None:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    targets = [
        {
            "id": "designacion-decreto-368",
            "pdf_path": NACION_DATA / "2026-05-20-primera.pdf",
            "pages": [3],
            "start": "SECRETARÍA DE CULTURA",
            "end": "PROCEDIMIENTOS ADMINISTRATIVOS",
            "part": "",
            "agent_kind": "primera",
        },
        {
            "id": "sociedad-ahnon",
            "pdf_path": NACION_DATA / "2026-05-20-segunda.pdf",
            "pages": [2, 3],
            "start": "AHNON S.A.",
            "end": "ALGORYX S.A.",
            "part": "SOCIEDADES ANÓNIMAS",
            "agent_kind": "segunda",
        },
        {
            "id": "licitacion-dir-regional-junin",
            "pdf_path": NACION_DATA / "2026-05-20-tercera.pdf",
            "pages": [33],
            "start": "DIRECCIÓN REGIONAL JUNÍN",
            "end": "HIDROVÍA",
            "part": "ADJUDICACIONES",
            "agent_kind": "tercera",
        },
    ]

    agents = {
        "primera": build_primera_agent(),
        "segunda": build_segunda_agent(),
        "tercera": build_tercera_agent(),
    }

    all_results: dict[str, dict[str, object]] = {}

    for target in targets:
        print(f"=== {target['id']} ===")
        item_texts: dict[str, str] = {}

        gaceta_profile = PROFILES[target["agent_kind"]]
        gaceta_items = GacetaBaselineAdapter(gaceta_profile)._parser.split(
            target["pdf_path"], pages=target["pages"]
        )
        gaceta_item = next(i for i in gaceta_items if target["start"].upper() in i.entity.upper())
        item_texts["gaceta_baseline"] = gaceta_item.body

        for name, adapter in CANDIDATES.items():
            try:
                result = adapter.convert(target["pdf_path"], target["pages"])
            except Exception as exc:  # noqa: BLE001 - one flaky call (e.g. API 503) shouldn't sink the run
                print(f"  {name}: SKIP (exception: {str(exc)[:150]})")
                continue
            if result.error:
                print(f"  {name}: SKIP ({result.error[:100]})")
                continue
            try:
                sliced = slice_between(result.markdown, target["start"], target["end"])
            except ValueError as exc:
                print(f"  {name}: SKIP ({exc})")
                continue
            item_texts[name] = strip_leading_heading_line(target["start"], sliced)

        target_results = {}
        for name, body in item_texts.items():
            item = Item(
                part=target["part"],
                entity=target["start"],
                body=body,
                from_page=target["pages"][0],
                to_page=target["pages"][-1],
            )
            agent = agents[target["agent_kind"]]
            prompt = f"Sección: {item.part}\nEntidad: {item.entity}\nCuerpo:\n{item.body}" + (
                f"\nLínea final: {item.final_line}" if item.final_line else ""
            )
            run = None
            for attempt in range(5):
                try:
                    run = await agent.run(prompt)
                    break
                except Exception as exc:  # noqa: BLE001 - transient API errors, retry regardless of type
                    print(f"  {name}: retry after {str(exc)[:150]}")
                    await asyncio.sleep(15)
            if run is None:
                print(f"  {name}: SKIP (extraction failed after retries)")
                continue
            target_results[name] = run.output.model_dump()
            print(f"  {name}: {run.output.model_dump()}")

        all_results[target["id"]] = target_results

    out_path = RESULTS_DIR / "fase3_downstream.json"
    out_path.write_text(json.dumps(all_results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nSaved {out_path}")


if __name__ == "__main__":
    asyncio.run(main())
