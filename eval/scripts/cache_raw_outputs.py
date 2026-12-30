"""Cache raw adapter markdown output to disk, one file per (page, candidate).

run_eval.py only ever wrote scored CSV rows and discarded the raw markdown text -
this script exists so later work (heading_filter.py, table_metrics.py) can reuse
already-generated MinerU/Docling/pymupdf4llm/gaceta_baseline output without paying
for another self-hosted run or - more importantly - without spending additional
Gemini API quota. Deliberately excludes gemini_vlm: that candidate's output is
already available inside pdf2md_eval/ground_truth/*.json (FASE2_CORPUS) or scored
in fase1.csv (PILOT_CORPUS) - re-running it here would burn quota for no new
information.

Usage:
  uv run python scripts/cache_raw_outputs.py
"""

from __future__ import annotations

from pathlib import Path

from gaceta.sources.nacion import PRIMERA, SEGUNDA, TERCERA

from pdf2md_eval.adapters.docling_adapter import DoclingAdapter
from pdf2md_eval.adapters.gaceta_baseline import GacetaBaselineAdapter
from pdf2md_eval.adapters.mineru_adapter import MinerUAdapter
from pdf2md_eval.adapters.pymupdf4llm_adapter import PyMuPdf4LlmAdapter
from pdf2md_eval.corpus import FASE2_CORPUS, PILOT_CORPUS, CorpusPage

RAW_DIR = Path(__file__).parent.parent / "pdf2md_eval" / "results" / "raw"
PROFILES = {"primera": PRIMERA, "segunda": SEGUNDA, "tercera": TERCERA}


def candidates_for(page: CorpusPage) -> dict[str, object]:
    out: dict[str, object] = {
        "pymupdf4llm": PyMuPdf4LlmAdapter(),
        "docling": DoclingAdapter(),
        "mineru": MinerUAdapter(),
    }
    if page.has_calibrated_profile:
        out["gaceta_baseline"] = GacetaBaselineAdapter(PROFILES[page.section])
    return out


def main() -> None:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    for page in [*PILOT_CORPUS, *FASE2_CORPUS]:
        pages = list(range(page.from_page, page.to_page + 1))
        for name, adapter in candidates_for(page).items():
            out_path = RAW_DIR / f"{page.id}__{name}.md"
            if out_path.exists():
                print(f"skip (cached): {out_path.name}")
                continue
            try:
                result = adapter.convert(page.pdf_path, pages)
            except Exception as exc:  # noqa: BLE001 - keep going on one flaky candidate/page
                print(f"FAILED {page.id} / {name}: {exc}")
                continue
            if result.error:
                print(f"FAILED {page.id} / {name}: {result.error}")
                continue
            out_path.write_text(result.markdown, encoding="utf-8")
            print(f"wrote {out_path}")


if __name__ == "__main__":
    main()
