"""Generate Fase 0 ground truth JSON files from the calibrated Nacion baseline.

Methodology (see the original eval plan; the local path is omitted in this copy):
Nacion already has a calibrated StyleProfile, so we bootstrap the reference text from
GacetaParser.split() restricted to each corpus page range (which naturally truncates
item bodies to the requested pages) rather than transcribing from scratch. Every page
was visually cross-checked against parser.render_bbox() renders before being accepted
here - see /tmp/gt_check/*.png from the session that authored this script for the
renders used during verification.

Known limitation: when a page range starts mid-item (no header visible in range), the
leading fragment belonging to the previous, out-of-range item is dropped by
ItemSplitter (it requires a header before it starts accumulating body text). This
affects nacion-primera-multipage-1 pages 9-11, whose reference text starts at
"Resolucion 78/2026" - the tail of the prior decree (which began on page 7) is not
included. Every other corpus page is fully self-contained.

Run: uv run python scripts/build_ground_truth.py
"""

from __future__ import annotations

import json

from gaceta.parser.parser import GacetaParser
from gaceta.sources.nacion import PRIMERA, SEGUNDA, TERCERA

from pdf2md_eval.adapters.gaceta_baseline import items_to_markdown
from pdf2md_eval.corpus import PILOT_CORPUS

PROFILES = {"primera": PRIMERA, "segunda": SEGUNDA, "tercera": TERCERA}

GROUND_TRUTH_DIR = (
    __import__("pathlib").Path(__file__).parent.parent / "pdf2md_eval" / "ground_truth"
)

KNOWN_LIMITATIONS = {
    "nacion-primera-multipage-1": (
        "Reference text starts at 'Resolucion 78/2026'; the tail of the previous "
        "decree (headered on page 7, outside this range) is dropped by ItemSplitter "
        "because it requires a header before accumulating body text."
    ),
}


def main() -> None:
    GROUND_TRUTH_DIR.mkdir(parents=True, exist_ok=True)
    for page in PILOT_CORPUS:
        profile = PROFILES[page.section]
        parser = GacetaParser(profile)
        page_range = list(range(page.from_page, page.to_page + 1))
        items = parser.split(page.pdf_path, pages=page_range)
        reference_text = items_to_markdown(items)

        record = {
            "id": page.id,
            "pdf_path": str(page.pdf_path.relative_to(page.pdf_path.parents[2])),
            "section": page.section,
            "from_page": page.from_page,
            "to_page": page.to_page,
            "content_type": page.content_type,
            "note": page.note,
            "method": (
                "bootstrapped from gaceta calibrated baseline "
                "(StyleProfile=nacion), visually verified against render_bbox() renders"
            ),
            "known_limitations": KNOWN_LIMITATIONS.get(page.id),
            "n_items": len(items),
            "reference_text": reference_text,
        }

        out_path = GROUND_TRUTH_DIR / f"{page.id}.json"
        out_path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"wrote {out_path} ({len(reference_text)} chars, {len(items)} items)")


if __name__ == "__main__":
    main()
