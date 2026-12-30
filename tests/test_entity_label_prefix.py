"""Synthetic tests for StyleProfile.entity_label_prefix_pattern (ItemSplitter).

Nación "NUEVOS"/"ANTERIORES" subsection labels share the H4 style and get glued
onto the next entity name by the vertical span merge. The label must be stripped
from a merged multi-line name, but a block whose only heading is the bare label
must survive (it used to be dropped entirely by span_filter).
"""

import re

import pymupdf

from gaceta.parser._split import ItemSplitter
from gaceta.parser.profile import HeaderStyle, StyleProfile
from gaceta.parser.types import Block, TextParagraph, TextSpan

LABEL = re.compile(r"^(?:NUEVOS|ANTERIORES)\s+")
SINGLE_LINE = pymupdf.Rect(0, 100, 300, 110.5)  # ~1 line of 14pt text
MULTI_LINE = pymupdf.Rect(0, 100, 300, 158)  # label line + gap + name line(s)


def _profile(pattern: re.Pattern[str] | None = LABEL) -> StyleProfile:
    return StyleProfile(
        headers={4: HeaderStyle(font="Bd", size=14.0, color=0)},
        default_section="SEGUNDA",
        entity_label_prefix_pattern=pattern,
    )


def _span(text: str, level: int | None, bbox: pymupdf.Rect = SINGLE_LINE) -> TextSpan:
    return TextSpan(
        font="Bd" if level else "Body",
        size=14.0 if level else 9.0,
        color=0,
        text=text,
        ascender=1.0,
        descender=0.1,
        origin=(0.0, 0.0),
        bbox=bbox,
        header_level=level,
    )


def _split(*spans: TextSpan, profile: StyleProfile | None = None) -> list:
    splitter = ItemSplitter(profile or _profile())
    blocks = [
        Block(bbox=s.bbox, paragraphs=[TextParagraph(bbox=s.bbox, spans=[s])]) for s in spans
    ]
    splitter.feed_page(0, blocks)
    return splitter.finish()


def test_glued_label_is_stripped_from_multiline_entity() -> None:
    items = _split(_span("NUEVOS ACTIVE CONSULTING S.A.", 4, MULTI_LINE), _span("Texto.", None))
    assert [i.entity for i in items] == ["ACTIVE CONSULTING S.A."]


def test_anteriores_label_is_stripped_too() -> None:
    items = _split(_span("ANTERIORES BANCO MARIVA S.A.", 4, MULTI_LINE), _span("Texto.", None))
    assert items[0].entity == "BANCO MARIVA S.A."


def test_bare_label_block_is_kept_not_dropped() -> None:
    items = _split(
        _span("NUEVOS", 4),
        _span("Partido: LUCIANA PONCE - LA IZQUIERDA DE LOS TRABAJADORES", None),
        _span("| col | col |\n|---|---|\n| a | b |", None),
    )
    assert len(items) == 1
    assert items[0].entity == "NUEVOS"
    assert "LUCIANA PONCE" in items[0].body


def test_single_line_real_name_starting_with_label_word_is_untouched() -> None:
    items = _split(_span("NUEVOS HORIZONTES S.A.", 4, SINGLE_LINE), _span("Texto.", None))
    assert items[0].entity == "NUEVOS HORIZONTES S.A."


def test_lowercase_label_word_is_not_a_label() -> None:
    items = _split(_span("Nuevos Rumbos S.R.L.", 4, MULTI_LINE), _span("Texto.", None))
    assert items[0].entity == "Nuevos Rumbos S.R.L."


def test_no_pattern_means_no_change() -> None:
    items = _split(
        _span("NUEVOS ACTIVE CONSULTING S.A.", 4, MULTI_LINE),
        _span("Texto.", None),
        profile=_profile(None),
    )
    assert items[0].entity == "NUEVOS ACTIVE CONSULTING S.A."


def test_bare_label_then_entity_does_not_create_empty_item() -> None:
    items = _split(
        _span("NUEVOS", 4),
        _span("ACME S.A.", 4, pymupdf.Rect(0, 200, 300, 210.5)),
        _span("Texto.", None),
    )
    assert [i.entity for i in items] == ["ACME S.A."]
