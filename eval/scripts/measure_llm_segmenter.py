"""Measure llm_segmenter.count_items_llm against ground-truth n_items for the corpus,
alongside the existing heading_filter heuristic for direct comparison.

Usage:
  uv run python scripts/measure_llm_segmenter.py
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from pdf2md_eval.corpus import FASE2_CORPUS, PILOT_CORPUS
from pdf2md_eval.heading_filter import count_items as count_items_heuristic
from pdf2md_eval.llm_segmenter import segment_llm

RAW_DIR = Path(__file__).parent.parent / "pdf2md_eval" / "results" / "raw"
GT_DIR = Path(__file__).parent.parent / "pdf2md_eval" / "ground_truth"
OUT = Path(__file__).parent.parent / "pdf2md_eval" / "results" / "fase1_5b_llm_segmenter.md"
COST_LOG = Path(__file__).parent.parent / "pdf2md_eval" / "results" / "cost_log.jsonl"


def _cost_log_entries_before() -> int:
    if not COST_LOG.exists():
        return 0
    return sum(1 for _ in COST_LOG.open(encoding="utf-8"))


async def main() -> None:
    rows: list[dict] = []
    start_line_count = _cost_log_entries_before()

    for page in [*PILOT_CORPUS, *FASE2_CORPUS]:
        raw_path = RAW_DIR / f"{page.id}__mineru.md"
        gt = json.loads((GT_DIR / f"{page.id}.json").read_text(encoding="utf-8"))
        n_gt = gt.get("n_items")

        if not raw_path.exists():
            rows.append(
                {
                    "page_id": page.id,
                    "n_gt": n_gt,
                    "heuristic": None,
                    "heuristic_match": False,
                    "llm": None,
                    "llm_match": False,
                    "llm_markers": [],
                    "note": "MISSING raw mineru cache",
                }
            )
            continue

        md = raw_path.read_text(encoding="utf-8")
        heuristic_count = count_items_heuristic(md)

        try:
            llm_items = await segment_llm(md, page_id=page.id)
            llm_count = len(llm_items)
            llm_markers = [i.marker for i in llm_items]
            note = ""
        except Exception as exc:  # noqa: BLE001 - one flaky page shouldn't sink the run
            llm_count = None
            llm_markers = []
            note = f"LLM call failed: {str(exc)[:200]}"

        rows.append(
            {
                "page_id": page.id,
                "n_gt": n_gt,
                "heuristic": heuristic_count,
                "heuristic_match": heuristic_count == n_gt,
                "llm": llm_count,
                "llm_match": llm_count == n_gt,
                "llm_markers": llm_markers,
                "note": note,
            }
        )
        print(
            f"{page.id:40s} GT={n_gt} heuristic={heuristic_count} "
            f"llm={llm_count} {note}"
        )

    # Cost: sum only the entries this run appended (avoid double-counting prior runs).
    cost_lines = COST_LOG.read_text(encoding="utf-8").splitlines()
    new_lines = cost_lines[start_line_count:]
    run_entries = [
        json.loads(line) for line in new_lines if json.loads(line).get("operation") == "llm_segmenter.segment"
    ]
    total_cost = sum(e["usd_est"] for e in run_entries)
    total_calls = len(run_entries)

    lines = [
        "# Fase 1.5b — Clasificador LLM barato vs. heading_filter heuristico",
        "",
        "Compara el heuristico de profundidad de heading (`heading_filter.py`) contra",
        "un clasificador LLM barato (`llm_segmenter.py`, modelo "
        f"`gemini-3.5-flash-lite`) que lee el texto crudo de MinerU directamente y",
        "devuelve markers verbatim de inicio de entidad, sin depender de la",
        "jerarquia de headings markdown.",
        "",
        "| page_id | n_items (GT) | heuristico | heur. match? | LLM | LLM match? | nota |",
        "|---|---:|---:|:---:|---:|:---:|---|",
    ]
    for r in rows:
        lines.append(
            f"| {r['page_id']} | {r['n_gt']} | {r['heuristic']} | "
            f"{'yes' if r['heuristic_match'] else 'no'} | {r['llm']} | "
            f"{'yes' if r['llm_match'] else 'no'} | {r['note']} |"
        )

    n_heuristic_match = sum(1 for r in rows if r["heuristic_match"])
    n_llm_match = sum(1 for r in rows if r["llm_match"])
    lines += [
        "",
        f"**Heuristico: {n_heuristic_match}/{len(rows)} exact matches.**",
        f"**LLM: {n_llm_match}/{len(rows)} exact matches.**",
        "",
        f"Costo de esta corrida: {total_calls} llamadas, "
        f"USD {total_cost:.4f} estimado (`gemini-3.5-flash-lite`).",
        "",
        "## Markers devueltos por el LLM (para el chequeo cualitativo)",
        "",
    ]
    for r in rows:
        if r["llm_markers"]:
            lines.append(f"- `{r['page_id']}`: {r['llm_markers']}")
    lines.append("")

    OUT.write_text("\n".join(lines), encoding="utf-8")
    print(f"\nwrote {OUT}")
    print(f"heuristic matches {n_heuristic_match}/{len(rows)}, llm matches {n_llm_match}/{len(rows)}")
    print(f"cost: {total_calls} calls, USD {total_cost:.4f}")


if __name__ == "__main__":
    asyncio.run(main())
