"""Generate Fase 2 ground truth JSON files.

Unlike Fase 0 (bootstrapped from the calibrated Nacion baseline), none of the Fase 2
pages have a calibrated StyleProfile available (GBA/CABA/Cordoba/Neuquen have none at
all; historical Nacion PDFs get 0 items from today's profile - confirmed empirically,
see corpus.py docstring). So ground truth here is bootstrapped from Gemini vision (the
best-quality candidate in Fase 1, CER ~0.03) and then visually cross-checked against
plain page renders by the author before being accepted - see the render_bbox-less
renders used during the session that authored this script.

Run: uv run python scripts/build_ground_truth_fase2.py
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from pdf2md_eval.adapters.gemini_vlm_adapter import GeminiVlmAdapter
from pdf2md_eval.corpus import FASE2_CORPUS

GROUND_TRUTH_DIR = Path(__file__).parent.parent / "pdf2md_eval" / "ground_truth"


def main() -> None:
    GROUND_TRUTH_DIR.mkdir(parents=True, exist_ok=True)
    adapter = GeminiVlmAdapter()

    for page in FASE2_CORPUS:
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
                "bootstrapped from gemini_vlm (no calibrated StyleProfile available "
                "for this province/era), visually cross-checked by the author against "
                "plain page renders"
            ),
            "known_limitations": (
                "No independently-sourced ground truth - Gemini is also one of the "
                "candidates being scored, so its own score on this page is optimistic "
                "by construction. Cross-checked visually but not transcribed from "
                "scratch. Treat gemini_vlm's CER/WER on FASE2_CORPUS as an upper bound "
                "on its own quality, not an independent measurement."
            ),
            "reference_text": result.markdown,
        }

        out_path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"wrote {out_path} ({len(result.markdown)} chars)")


if __name__ == "__main__":
    main()
