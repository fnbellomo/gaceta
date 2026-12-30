"""Score gaceta_baseline against the independent NACION_QA_CORPUS ground truth.

Unlike run_eval.py (which compares 5 candidates against ground truth bootstrapped
FROM gaceta_baseline itself for PILOT_CORPUS - circular), this measures
gaceta_baseline's own segmentation accuracy against ground truth that never
consulted it, for the first time.

Usage:
  uv run python scripts/run_nacion_qa.py
"""

from __future__ import annotations

import json
from pathlib import Path

from gaceta.sources.nacion import PRIMERA, SEGUNDA, TERCERA

from pdf2md_eval.adapters.gaceta_baseline import GacetaBaselineAdapter
from pdf2md_eval.metrics import cer, wer
from pdf2md_eval.nacion_qa_corpus import NACION_QA_CORPUS

GROUND_TRUTH_DIR = Path(__file__).parent.parent / "pdf2md_eval" / "ground_truth"
OUT = Path(__file__).parent.parent / "pdf2md_eval" / "results" / "fase_nacion_qa.md"
PROFILES = {"primera": PRIMERA, "segunda": SEGUNDA, "tercera": TERCERA}


def main() -> None:
    rows: list[dict] = []

    for page in NACION_QA_CORPUS:
        gt = json.loads((GROUND_TRUTH_DIR / f"{page.id}.json").read_text(encoding="utf-8"))
        n_gt = gt["n_items"]
        has_table = gt.get("has_table", False)

        adapter = GacetaBaselineAdapter(PROFILES[page.section])
        pages = list(range(page.from_page, page.to_page + 1))
        items = adapter._parser.split(page.pdf_path, pages=pages)

        n_gaceta = len(items)
        full_text = "\n\n".join(f"{it.entity}\n{it.body}" for it in items)
        c = cer(gt["reference_text"], full_text)
        w = wer(gt["reference_text"], full_text)

        table_present = None
        if has_table:
            # Cheap heuristic, not exact match: does *some* item's body contain a
            # markdown table pipe row, i.e. did the _extract_tables() fix actually
            # inject something here (vs. silently staying empty as it did pre-fix).
            table_present = any("|" in it.body and "---" in it.body for it in items)

        rows.append(
            {
                "page_id": page.id,
                "n_gt": n_gt,
                "n_gaceta": n_gaceta,
                "match": n_gaceta == n_gt,
                "cer": round(c, 4),
                "wer": round(w, 4),
                "has_table": has_table,
                "table_present": table_present,
            }
        )
        print(
            f"{page.id:35s} GT={n_gt} gaceta={n_gaceta} match={n_gaceta == n_gt} "
            f"cer={c:.4f} has_table={has_table} table_present={table_present}"
        )

    n_match = sum(1 for r in rows if r["match"])
    table_rows = [r for r in rows if r["has_table"]]
    n_table_ok = sum(1 for r in table_rows if r["table_present"])

    lines = [
        "# QA independiente de Nación (gaceta_baseline, StyleProfile calibrado)",
        "",
        "A diferencia de PILOT_CORPUS (ground truth bootstrapeado DESDE el propio",
        "gaceta_baseline - circular, ver fase0_findings.md), este corpus usa ground",
        "truth bootstrapeado SOLO de Gemini vision + verificación manual, sin",
        "consultar gaceta_baseline en ningún momento (ver",
        "scripts/build_ground_truth_nacion_qa.py). 12 páginas: 2 dirigidas a las 7",
        "páginas con tabla real detectadas por pymupdf (ver el fix de",
        "gaceta/gaceta/parser/_extract.py) + 10 páginas elegidas al azar",
        "(`random.Random(42)`) entre las 205 páginas de las 3 PDF de Nación",
        "calibradas, excluyendo las 6 ya usadas en PILOT_CORPUS.",
        "",
        "| page_id | n_items (GT) | n_items (gaceta) | match? | CER | tiene tabla? | tabla presente? |",
        "|---|---:|---:|:---:|---:|:---:|:---:|",
    ]
    for r in rows:
        lines.append(
            f"| {r['page_id']} | {r['n_gt']} | {r['n_gaceta']} | "
            f"{'yes' if r['match'] else 'no'} | {r['cer']} | "
            f"{'yes' if r['has_table'] else 'no'} | "
            f"{'yes' if r['table_present'] else ('no' if r['table_present'] is False else '-')} |"
        )

    lines += [
        "",
        f"**Segmentación (n_items exact match): {n_match}/{len(rows)}.**",
        f"**Tablas: contenido presente en {n_table_ok}/{len(table_rows)} páginas con tabla real** "
        "(post-fix de _extract.py).",
        "",
    ]

    OUT.write_text("\n".join(lines), encoding="utf-8")
    print(f"\nwrote {OUT}")
    print(f"n_items match: {n_match}/{len(rows)}")
    print(f"table content present: {n_table_ok}/{len(table_rows)}")


if __name__ == "__main__":
    main()
