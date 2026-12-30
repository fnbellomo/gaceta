"""
Style discovery script for Boletín Oficial Nación PDFs.

Run from the gaceta/ directory:
    uv run python scripts/inspect_nacion.py

Prints a DataFrame per PDF sorted by size desc, span_count asc.
Low span-count at large size → header candidate.
Copy the (font, size, color) values into gaceta/sources/nacion.py.
"""

from pathlib import Path

from gaceta.parser import inspect_styles

DATA = Path(__file__).parent.parent / "data" / "nacion"

PDFS = [
    ("segunda", "2025-06-13-seccion-segunda.pdf"),
    ("segunda", "2025-09-16-seccion-segunda.pdf"),
    ("tercera", "2025-06-13-seccion-tercera.pdf"),
    ("tercera", "2025-09-16-seccion-tercera.pdf"),
]

for section, filename in PDFS:
    path = DATA / filename
    print(f"\n{'='*80}")
    print(f"  {filename}  [{section}]")
    print(f"{'='*80}")
    df = inspect_styles(path, pages=list(range(5)))
    df_sorted = df.sort_values(["size", "span_count"], ascending=[False, True]).reset_index(drop=True)
    print(df_sorted.to_string(max_colwidth=50))
    print()
