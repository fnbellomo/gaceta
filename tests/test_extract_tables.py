"""Tests for the table-content-loss fix in _extract.py.

Before this fix, table bboxes were only used to exclude spans that intersected
them - the actual table content was never captured anywhere, so it silently
vanished from Item.body. See _extract._extract_tables() docstring.
"""

from pathlib import Path

import pymupdf

from .conftest import require_fixture
from gaceta.parser import GacetaParser
from gaceta.parser._extract import _extract_tables
from gaceta.sources.nacion import PRIMERA

FIXTURES = Path(__file__).parent / "fixtures" / "nacion"


class _FakeHeader:
    def __init__(self, bbox: pymupdf.Rect) -> None:
        self.bbox = bbox


class _FakeTable:
    """Minimal stand-in for pymupdf.table.Table - only the attributes/methods
    _extract_tables() actually uses, so this test needs no real PDF."""

    def __init__(self, bbox: pymupdf.Rect, markdown: str) -> None:
        self.bbox = bbox
        self.header = _FakeHeader(bbox)
        self._markdown = markdown

    def to_markdown(self) -> str:
        return self._markdown


class _FakePage:
    def __init__(self, tables: list) -> None:
        self._tables = tables

    def find_tables(self, clip: pymupdf.Rect):
        return self._tables

    def get_text(self, clip: pymupdf.Rect) -> str:
        return ""


def test_extract_tables_builds_block_with_markdown_text() -> None:
    bbox = pymupdf.Rect(10, 20, 200, 100)
    table = _FakeTable(bbox, "|A|B|\n|---|---|\n|1|2|")
    page = _FakePage([table])

    bboxes, blocks = _extract_tables(page, clip=pymupdf.Rect(0, 0, 600, 800))

    assert bboxes == [bbox]
    assert len(blocks) == 1
    block = blocks[0]
    assert block.bbox == bbox
    assert len(block.paragraphs) == 1
    assert len(block.paragraphs[0].spans) == 1
    span = block.paragraphs[0].spans[0]
    assert span.text == "|A|B|\n|---|---|\n|1|2|"
    assert span.font == "__table__"
    assert span.header_level is None


def test_extract_tables_skips_empty_markdown() -> None:
    bbox = pymupdf.Rect(0, 0, 10, 10)
    table = _FakeTable(bbox, "   ")
    page = _FakePage([table])

    bboxes, blocks = _extract_tables(page, clip=pymupdf.Rect(0, 0, 600, 800))

    assert bboxes == [bbox]  # still excluded from the text stream
    assert blocks == []  # but no synthetic block for empty content


def test_extract_tables_no_tables_on_page() -> None:
    page = _FakePage([])
    bboxes, blocks = _extract_tables(page, clip=pymupdf.Rect(0, 0, 600, 800))
    assert bboxes == []
    assert blocks == []


def test_regression_table_content_survives_into_item_body() -> None:
    """Real fixture that motivated this fix: nacion/2026-05-20-primera.pdf page 55
    has a "TASA ACTIVA" interest-rate table inside the BANCO DE LA NACIÓN ARGENTINA
    item. Before the fix, item.body had none of the table's data at all."""
    pdf = require_fixture(FIXTURES / "2026-05-20-primera.pdf")
    parser = GacetaParser(PRIMERA)
    items = parser.split(str(pdf), pages=[55])

    banco = next(i for i in items if "BANCO DE LA NACIÓN ARGENTINA" in i.entity)
    assert "TASA ACTIVA" in banco.body
    assert "25,11" in banco.body


def test_table_span_flows_through_entity_footer_state_machine() -> None:
    """Fase 1.4: synthetic __table__ spans have header_level=None and must land
    in the body of an entity_pattern/footer_pattern-driven item, same as text."""
    import re

    from gaceta.parser._split import ItemSplitter
    from gaceta.parser.profile import StyleProfile
    from gaceta.parser.types import Block, TextParagraph, TextSpan

    profile = StyleProfile(
        headers={},
        default_section="X",
        entity_pattern=re.compile(r"^AVISO"),
        footer_pattern=re.compile(r"^Vence:"),
    )
    rect = pymupdf.Rect(0, 0, 100, 20)

    def span(text: str, font: str = "Body") -> TextSpan:
        return TextSpan(
            font=font, size=10.0, color=0, text=text,
            ascender=1.0, descender=0.1, origin=(0.0, 0.0),
            bbox=rect, header_level=None,
        )

    splitter = ItemSplitter(profile)
    splitter.feed_page(0, [
        Block(bbox=rect, paragraphs=[TextParagraph(bbox=rect, spans=[span("AVISO 1")])]),
        Block(
            bbox=rect,
            paragraphs=[TextParagraph(
                bbox=rect,
                spans=[span("|A|B|\n|1|2|", font="__table__")],
            )],
        ),
        Block(bbox=rect, paragraphs=[TextParagraph(bbox=rect, spans=[span("Vence: 01-01-2026")])]),
    ])
    items = splitter.finish()
    assert len(items) == 1
    assert "|A|B|" in items[0].body
    assert items[0].final_line.startswith("Vence:")
