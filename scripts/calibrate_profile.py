"""
Heuristic calibration assistant: suggest a StyleProfile from a sample PDF.

Run from the gaceta/ directory:
    uv run python scripts/calibrate_profile.py path/to/sample.pdf --pages 0-4

Prints the ranked style table, a ready-to-paste StyleProfile snippet (flagging
low-confidence levels), and saves render_bbox() images of the given pages with the
suggested profile overlaid to --out-dir for visual review before promoting the
suggestion into gaceta/sources/{provincia}.py.

This does not replace visual review - see gaceta/parser/calibrate.py docstring for
why some levels (same point size used for two header levels) can't be resolved from
style statistics alone.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from gaceta.parser.calibrate import suggest_profile
from gaceta.parser.parser import GacetaParser
from gaceta.parser.profile import StyleProfile


_DEFAULT_PAGES = list(range(5))


def parse_pages(spec: str | None) -> list[int]:
    if spec is None:
        return _DEFAULT_PAGES
    pages: list[int] = []
    for part in spec.split(","):
        if "-" in part:
            start, end = part.split("-")
            pages.extend(range(int(start), int(end) + 1))
        else:
            pages.append(int(part))
    return pages


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path)
    parser.add_argument(
        "--pages", type=str, default=None, help="e.g. '0-4' or '0,2,5' (default: first 5 pages)"
    )
    parser.add_argument("--out-dir", type=Path, default=Path("/tmp/calibration_review"))
    args = parser.parse_args()

    pages = parse_pages(args.pages)
    suggestion = suggest_profile(args.pdf, pages)

    print(f"\n{'=' * 80}\nBody-text baseline (excluded from candidates)\n{'=' * 80}")
    print(
        f"  font={suggestion.body_baseline['font']!r} "
        f"size={suggestion.body_baseline['size']} "
        f"span_count={suggestion.body_baseline['span_count']}"
    )

    print(f"\n{'=' * 80}\nRanked candidates (top 10)\n{'=' * 80}")
    columns = ["font", "size", "hex_color", "span_count", "header_score", "example"]
    print(suggestion.ranked[columns].head(10).to_string(max_colwidth=40))

    print(f"\n{'=' * 80}\nSuggested StyleProfile\n{'=' * 80}")
    print(suggestion.to_code())

    for level, conf in suggestion.confidence.items():
        if conf == "low":
            print(f"\n⚠ level {level}: LOW CONFIDENCE - two or more candidates share a size;")
            print("  review the render below before trusting this assignment.")

    args.out_dir.mkdir(parents=True, exist_ok=True)
    review_profile = StyleProfile(headers=suggestion.headers)
    images = GacetaParser(review_profile).render_bbox(args.pdf, pages=pages)
    for page_num, image in zip(pages, images, strict=True):
        out_path = args.out_dir / f"page_{page_num}.png"
        image.save(out_path)
    print(f"\nSaved {len(images)} review render(s) to {args.out_dir}/")


if __name__ == "__main__":
    main()
