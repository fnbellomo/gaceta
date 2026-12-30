from pdf2md_eval.llm_segmenter import build_segments

TEXT = (
    "## SECCION\n\n"
    "Decreto 368/2026 designa a Juan Perez.\n\n"
    "Resto del cuerpo del primer item.\n\n"
    "Decreto 400/2026 designa a Maria Gomez.\n\n"
    "Resto del cuerpo del segundo item.\n\n"
    "Decreto 450/2026 designa a Ana Ruiz.\n\n"
    "Resto del cuerpo del tercer item."
)


def test_locates_markers_in_order():
    markers = ["Decreto 368/2026", "Decreto 400/2026", "Decreto 450/2026"]
    items = build_segments(TEXT, markers)
    assert [i.marker for i in items] == markers
    assert items[0].body.startswith("Decreto 368/2026")
    assert "Decreto 400/2026" not in items[0].body
    assert items[1].body.startswith("Decreto 400/2026")
    assert items[2].body.startswith("Decreto 450/2026")
    assert items[2].body.endswith("tercer item.")


def test_drops_markers_not_found_verbatim():
    markers = ["Decreto 368/2026", "un marker inventado que no existe", "Decreto 450/2026"]
    items = build_segments(TEXT, markers)
    assert [i.marker for i in items] == ["Decreto 368/2026", "Decreto 450/2026"]


def test_reorders_markers_by_actual_position():
    # LLM gave them in the "wrong" order relative to the text.
    markers = ["Decreto 450/2026", "Decreto 368/2026", "Decreto 400/2026"]
    items = build_segments(TEXT, markers)
    assert [i.marker for i in items] == [
        "Decreto 368/2026",
        "Decreto 400/2026",
        "Decreto 450/2026",
    ]


def test_empty_markers_returns_empty_list():
    assert build_segments(TEXT, []) == []


def test_no_markers_found_returns_empty_list():
    assert build_segments(TEXT, ["esto no aparece en ningun lado"]) == []
