"""Measure heading_filter.count_items against ground-truth n_items for the corpus.

Usage:
  uv run python scripts/measure_heading_filter.py
"""

from __future__ import annotations

import json
from pathlib import Path

from pdf2md_eval.corpus import FASE2_CORPUS, PILOT_CORPUS
from pdf2md_eval.heading_filter import count_items, parse_headings

RAW_DIR = Path(__file__).parent.parent / "pdf2md_eval" / "results" / "raw"
GT_DIR = Path(__file__).parent.parent / "pdf2md_eval" / "ground_truth"
OUT = Path(__file__).parent.parent / "pdf2md_eval" / "results" / "fase1_5_heading_filter.md"


def main() -> None:
    rows: list[dict] = []
    for page in [*PILOT_CORPUS, *FASE2_CORPUS]:
        raw_path = RAW_DIR / f"{page.id}__mineru.md"
        gt = json.loads((GT_DIR / f"{page.id}.json").read_text(encoding="utf-8"))
        n_gt = gt.get("n_items")
        if not raw_path.exists():
            rows.append(
                {
                    "page_id": page.id,
                    "n_gt": n_gt,
                    "filtered": None,
                    "raw_headings": None,
                    "match": False,
                    "note": "MISSING raw mineru cache",
                }
            )
            continue
        md = raw_path.read_text(encoding="utf-8")
        filtered = count_items(md)
        raw_headings = len(parse_headings(md))
        rows.append(
            {
                "page_id": page.id,
                "n_gt": n_gt,
                "filtered": filtered,
                "raw_headings": raw_headings,
                "match": filtered == n_gt,
                "note": "",
            }
        )

    lines = [
        "# Fase 1.5 — Heading filter sobre salida MinerU",
        "",
        "Heurística en `pdf2md_eval/heading_filter.py`: filtrar headings espurios",
        "y tomar la profundidad de heading no-espuria más profunda que se repite",
        "como frontera de entidad.",
        "",
        "| page_id | n_items (GT) | count_items (filtrado) | headings crudos | match? |",
        "|---|---:|---:|---:|:---:|",
    ]
    for r in rows:
        lines.append(
            f"| {r['page_id']} | {r['n_gt']} | {r['filtered']} | {r['raw_headings']} | "
            f"{'yes' if r['match'] else 'no'} |"
        )
    n_match = sum(1 for r in rows if r["match"])
    lines += [
        "",
        f"**Exact matches: {n_match}/{len(rows)}**",
        "",
        "## Notas por página que no matchea",
        "",
    ]
    for r in rows:
        if r["match"]:
            continue
        lines.append(f"- `{r['page_id']}`: GT={r['n_gt']} filtrado={r['filtered']} "
                     f"crudos={r['raw_headings']} {r['note']}")
    lines += [
        "",
        "## n_items agregados a FASE2 ground truth",
        "",
        "Contados desde `reference_text` / notas del JSON:",
        "",
        "- gba-oficial-redeterminacion-1/2, caba, neuquen, nacion-2000: 1 entidad cada uno",
        "- cordoba-sociedades-asambleas-1: 7 ## de asamblea (### lugares no cuentan)",
        "- nacion-historico-2010-designaciones-1: 4 ## de organismo con decreto",
        "",
        "## Conclusión",
        "",
        "(se completa tras inspeccionar mismatches)",
        "",
    ]
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print(f"wrote {OUT}")
    print(f"matches {n_match}/{len(rows)}")
    for r in rows:
        print(r)


if __name__ == "__main__":
    main()
