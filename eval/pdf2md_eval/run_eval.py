"""Run every adapter over a corpus and score against ground truth.

Usage:
  uv run python -m pdf2md_eval.run_eval        # Fase 1: PILOT_CORPUS (Nacion, calibrated)
  uv run python -m pdf2md_eval.run_eval fase2   # Fase 2: FASE2_CORPUS (other provinces + historico)

Writes pdf2md_eval/results/{fase1,fase2}.csv and prints a summary table.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
from gaceta.sources.nacion import PRIMERA, SEGUNDA, TERCERA

from pdf2md_eval.adapters.base import AdapterResult, Pdf2MdAdapter
from pdf2md_eval.adapters.docling_adapter import DoclingAdapter
from pdf2md_eval.adapters.gaceta_baseline import GacetaBaselineAdapter
from pdf2md_eval.adapters.gemini_vlm_adapter import GeminiVlmAdapter
from pdf2md_eval.adapters.mineru_adapter import MinerUAdapter
from pdf2md_eval.adapters.pymupdf4llm_adapter import PyMuPdf4LlmAdapter
from pdf2md_eval.corpus import FASE2_CORPUS, PILOT_CORPUS, CorpusPage
from pdf2md_eval.metrics import evaluate

GROUND_TRUTH_DIR = Path(__file__).parent / "ground_truth"
RESULTS_DIR = Path(__file__).parent / "results"
PROFILES = {"primera": PRIMERA, "segunda": SEGUNDA, "tercera": TERCERA}
CANDIDATE_NAMES = ["gaceta_baseline", "pymupdf4llm", "docling", "mineru", "gemini_vlm"]


def load_reference(page: CorpusPage) -> str:
    record = json.loads((GROUND_TRUTH_DIR / f"{page.id}.json").read_text(encoding="utf-8"))
    return record["reference_text"]


def build_adapters() -> dict[str, Pdf2MdAdapter]:
    return {
        "gaceta_baseline_primera": GacetaBaselineAdapter(PRIMERA),
        "gaceta_baseline_segunda": GacetaBaselineAdapter(SEGUNDA),
        "gaceta_baseline_tercera": GacetaBaselineAdapter(TERCERA),
        "pymupdf4llm": PyMuPdf4LlmAdapter(),
        "docling": DoclingAdapter(),
        "mineru": MinerUAdapter(),
        "gemini_vlm": GeminiVlmAdapter(),
    }


def adapter_for_page(
    adapters: dict[str, Pdf2MdAdapter], page: CorpusPage, name: str
) -> Pdf2MdAdapter | None:
    if name == "gaceta_baseline":
        if not page.has_calibrated_profile:
            return None
        return adapters[f"gaceta_baseline_{page.section}"]
    return adapters[name]


def run_corpus(corpus: list[CorpusPage], output_name: str) -> pd.DataFrame:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    adapters = build_adapters()

    rows = []
    for page in corpus:
        reference = load_reference(page)
        for candidate in CANDIDATE_NAMES:
            adapter = adapter_for_page(adapters, page, candidate)
            if adapter is None:
                row = {
                    "page_id": page.id,
                    "content_type": page.content_type,
                    "candidate": candidate,
                    "latency_s": None,
                    "input_tokens": None,
                    "output_tokens": None,
                    "error": "not_calibrated",
                }
                rows.append(row)
                print(f"{page.id:40s} {candidate:15s} skipped (no calibrated profile)")
                continue

            pages = list(range(page.from_page, page.to_page + 1))
            try:
                result = adapter.convert(page.pdf_path, pages)
            except Exception as exc:  # noqa: BLE001 - one flaky call (e.g. API 429) shouldn't sink the run
                result = AdapterResult(markdown="", latency_s=0.0, error=str(exc)[:2000])

            row = {
                "page_id": page.id,
                "content_type": page.content_type,
                "candidate": candidate,
                "latency_s": round(result.latency_s, 2),
                "input_tokens": result.input_tokens,
                "output_tokens": result.output_tokens,
                "error": result.error,
            }
            if result.error is None:
                row.update(
                    {
                        k: round(v, 4) if v is not None else None
                        for k, v in evaluate(reference, result.markdown).items()
                    }
                )
            rows.append(row)
            print(
                f"{page.id:40s} {candidate:15s} cer={row.get('cer')} wer={row.get('wer')} "
                f"order={row.get('reading_order_score')} latency_s={row['latency_s']} "
                f"error={row['error']}"
            )

    df = pd.DataFrame(rows)
    out_path = RESULTS_DIR / f"{output_name}.csv"
    df.to_csv(out_path, index=False)
    print(f"\nSaved {out_path}")

    print("\n=== Mean by candidate ===")
    print(df.groupby("candidate")[["cer", "wer", "latency_s"]].mean(numeric_only=True))
    return df


def main() -> None:
    if len(sys.argv) > 1 and sys.argv[1] == "fase2":
        run_corpus(FASE2_CORPUS, "fase2")
    else:
        run_corpus(PILOT_CORPUS, "fase1")


if __name__ == "__main__":
    main()
