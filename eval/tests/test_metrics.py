from pdf2md_eval.metrics import cer, normalize_text, reading_order_score, wer

PARA_A = "This is the first paragraph with enough characters to count as one for order scoring."
PARA_B = "This is the second paragraph, also long enough, describing something else entirely."
PARA_C = "This is the third and final paragraph, completing a three paragraph reference page."

REFERENCE = f"{PARA_A}\n\n{PARA_B}\n\n{PARA_C}"


def test_identical_text_has_zero_error() -> None:
    assert cer(REFERENCE, REFERENCE) == 0.0
    assert wer(REFERENCE, REFERENCE) == 0.0
    assert reading_order_score(REFERENCE, REFERENCE) == 1.0


def test_cer_detects_typo() -> None:
    hypothesis = REFERENCE.replace("first", "frist")
    assert 0.0 < cer(REFERENCE, hypothesis) < 0.05


def test_reading_order_detects_shuffle() -> None:
    shuffled = f"{PARA_C}\n\n{PARA_A}\n\n{PARA_B}"
    score = reading_order_score(REFERENCE, shuffled)
    assert score is not None
    assert score < 1.0


def test_reading_order_none_for_single_paragraph() -> None:
    assert reading_order_score(PARA_A, PARA_A) is None


def test_markdown_headers_are_ignored_by_cer() -> None:
    hypothesis = f"## Header\n\n{REFERENCE}"
    reference_with_header = f"### Header\n\n{REFERENCE}"
    assert cer(reference_with_header, hypothesis) == 0.0


def test_reading_order_identical_with_duplicate_paragraphs() -> None:
    # Two items repeat an identical short line ("Ejercicio: 2026"-style boilerplate).
    # A naive independent-argmax match would collapse both references onto the same
    # hypothesis index and report a false order violation; one-to-one assignment must not.
    duplicate = "Ejercicio: 2026, tramitado bajo expediente administrativo numero uno."
    reference = f"{PARA_A}\n\n{duplicate}\n\n{PARA_B}\n\n{duplicate}\n\n{PARA_C}"
    assert reading_order_score(reference, reference) == 1.0


def test_html_and_markdown_tables_with_same_data_have_zero_cer() -> None:
    # Fase 2 finding: MinerU emits raw HTML tables, Docling/Gemini emit Markdown
    # pipe-tables, for identical cell data. CER must not penalize the format choice.
    markdown_table = (
        "| APELLIDO | NOMBRES | NIVEL |\n"
        "| :--- | :--- | :---: |\n"
        "| ACUNA | Alejandro | C |\n"
        "| ANDRADA | Mariano | D |"
    )
    html_table = (
        "<table><tr><td>APELLIDO</td><td>NOMBRES</td><td>NIVEL</td></tr>"
        "<tr><td>ACUNA</td><td>Alejandro</td><td>C</td></tr>"
        "<tr><td>ANDRADA</td><td>Mariano</td><td>D</td></tr></table>"
    )
    assert cer(markdown_table, html_table) == 0.0


def test_normalize_text_strips_table_markup_not_content() -> None:
    assert normalize_text("| A | B |\n| :--- | :--- |\n| x | y |") == "A B x y"
