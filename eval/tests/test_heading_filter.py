from pdf2md_eval.heading_filter import count_items, pick_entity_depth, parse_headings, segment


def test_filters_spurious_headings_to_two_entities() -> None:
    md = """\
## SECRETARÍA DE CULTURA

### Decreto 123/2026

Texto del decreto.

### Ejercicio: 2026

Más texto.

## MINISTERIO DE ECONOMÍA

### Decreto 456/2026

Otro cuerpo.
"""
    assert count_items(md) == 2


def test_only_spurious_heading_yields_no_entity_depth() -> None:
    # Current behavior: if every heading matches a spurious pattern, real is empty
    # and pick_entity_depth returns None — documented here so we don't silently
    # change it without updating fase1_5_heading_filter.md.
    md = "### Decreto 999/2026\n\nSolo un label de decreto."
    headings = parse_headings(md)
    assert pick_entity_depth(headings) is None
    assert segment(md) == []


def test_no_headings_returns_empty_segment_but_one_item() -> None:
    # segment() has nothing to split on; count_items() treats body-only pages as
    # a single entity (see neuquen / caba fragment cases in fase1_5_heading_filter.md).
    assert segment("texto plano sin headings") == []
    assert count_items("texto plano sin headings") == 1


def test_realistic_mineru_partido_page() -> None:
    from pathlib import Path

    raw = (
        Path(__file__).parent.parent
        / "pdf2md_eval"
        / "results"
        / "raw"
        / "nacion-segunda-partido-1__mineru.md"
    )
    if not raw.exists():
        # Cache still building; skip rather than fail the suite mid-Paso-2.
        import pytest

        pytest.skip(f"raw cache missing: {raw.name}")
    # Ground truth n_items for this page is 3.
    assert count_items(raw.read_text(encoding="utf-8")) == 3
