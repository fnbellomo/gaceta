from pdf2md_eval.table_metrics import cell_accuracy, parse_table


def test_markdown_table_identical_is_perfect() -> None:
    ref = [["A", "B"], ["1", "2"]]
    md = "| A | B |\n| --- | --- |\n| 1 | 2 |"
    assert cell_accuracy(ref, parse_table(md)) == 1.0


def test_html_table_same_data_is_perfect() -> None:
    ref = [["A", "B"], ["1", "2"]]
    html = "<table><tr><td>A</td><td>B</td></tr><tr><td>1</td><td>2</td></tr></table>"
    assert cell_accuracy(ref, parse_table(html)) == 1.0


def test_one_wrong_cell_fraction() -> None:
    ref = [["A", "B"], ["1", "2"]]  # 4 cells
    hyp = [["A", "B"], ["1", "X"]]
    assert cell_accuracy(ref, hyp) == 3 / 4


def test_empty_reference_is_zero() -> None:
    assert cell_accuracy([], [["A"]]) == 0.0
