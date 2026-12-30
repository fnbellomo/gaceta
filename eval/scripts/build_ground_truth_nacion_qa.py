"""Generate ground truth JSON for NACION_QA_CORPUS.

Unlike PILOT_CORPUS (bootstrapped from gaceta_baseline itself - circular, see
results/fase0_findings.md), this deliberately does NOT consult gaceta_baseline at
all: bootstrapped from Gemini vision only, same method as build_ground_truth_fase2.py
used for the uncalibrated provinces. The whole point of this corpus is an
independent check of the calibrated Nacion StyleProfile, so gaceta_baseline must not
contribute to its own ground truth this time.

n_items and has_table are NOT written by this script - add them by hand afterward
by reading reference_text (and the PDF directly where ambiguous), same as was done
for FASE2_CORPUS in the previous plan.

Run: uv run python scripts/build_ground_truth_nacion_qa.py
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from pdf2md_eval.adapters.gemini_vlm_adapter import GeminiVlmAdapter
from pdf2md_eval.nacion_qa_corpus import NACION_QA_CORPUS

GROUND_TRUTH_DIR = Path(__file__).parent.parent / "pdf2md_eval" / "ground_truth"


def main() -> None:
    GROUND_TRUTH_DIR.mkdir(parents=True, exist_ok=True)
    adapter = GeminiVlmAdapter()

    for page in NACION_QA_CORPUS:
        out_path = GROUND_TRUTH_DIR / f"{page.id}.json"
        if out_path.exists():
            print(f"skip (exists): {out_path.name}")
            continue

        page_range = list(range(page.from_page, page.to_page + 1))

        result = None
        for attempt in range(6):
            try:
                result = adapter.convert(page.pdf_path, page_range)
            except Exception as exc:  # noqa: BLE001 - transient API errors, retry regardless of type
                print(f"  retry {page.id} after exception: {str(exc)[:150]}")
                time.sleep(15)
                continue
            if result.error is None:
                break
            print(f"  retry {page.id} after error: {result.error[:150]}")
            time.sleep(15)
        else:
            raise RuntimeError(f"Gemini failed after retries for {page.id}")
        assert result is not None

        record = {
            "id": page.id,
            "pdf_path": str(page.pdf_path.relative_to(page.pdf_path.parents[2])),
            "section": page.section,
            "from_page": page.from_page,
            "to_page": page.to_page,
            "content_type": page.content_type,
            "note": page.note,
            "method": (
                "bootstrapped from gemini_vlm ONLY - deliberately not consulting "
                "gaceta_baseline, to independently validate the calibrated Nacion "
                "StyleProfile instead of circularly checking it against itself"
            ),
            "known_limitations": (
                "No independently-sourced ground truth beyond Gemini vision + manual "
                "visual cross-check - same caveat as FASE2_CORPUS. n_items and "
                "has_table added by hand after generation, not by this script."
            ),
            "reference_text": result.markdown,
        }

        out_path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"wrote {out_path} ({len(result.markdown)} chars)")


if __name__ == "__main__":
    main()
