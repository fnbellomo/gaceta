"""
Unit tests for ItemSplitter.

All tests are pure Python — no PDF files needed.
Tests cover each state machine transition and its edge cases.
"""

import re

import pymupdf

from gaceta.parser._split import ItemSplitter
from gaceta.parser.profile import HeaderStyle, StyleProfile
from gaceta.parser.schemas import Item
from gaceta.parser.types import Block, TextParagraph, TextSpan

DUMMY_RECT = pymupdf.Rect(0, 0, 100, 20)

PROFILE = StyleProfile(
    headers={
        2: HeaderStyle(font="H2Font", size=24.0, color=0),
        3: HeaderStyle(font="H3Font", size=18.0, color=0),
        4: HeaderStyle(font="H4Font", size=14.0, color=0),
    },
    h3_as_h2_patterns=["PARTIDOS POLÍTICOS"],
)


def make_span(text: str, header_level: int | None) -> TextSpan:
    return TextSpan(
        font="BodyFont",
        size=10.0,
        color=0,
        text=text,
        ascender=1.0,
        descender=0.1,
        origin=(0.0, 0.0),
        bbox=DUMMY_RECT,
        header_level=header_level,
    )


def make_block(*spans: TextSpan) -> Block:
    paragraphs = [TextParagraph(bbox=DUMMY_RECT, spans=[span]) for span in spans]
    return Block(bbox=DUMMY_RECT, paragraphs=paragraphs)


# ─── Basic extraction ─────────────────────────────────────────────────────────


def test_single_item_extracted() -> None:
    splitter = ItemSplitter(PROFILE)
    splitter.feed_page(0, [
        make_block(make_span("SOCIEDADES", 2)),
        make_block(make_span("ACME S.A.", 4)),
        make_block(make_span("Texto del anuncio.", None)),
        make_block(make_span("e. 27/04/2026 N° 12345/26 v. 27/04/2026", None)),
    ])
    items = splitter.finish()
    assert len(items) == 1
    assert items[0].part == "SOCIEDADES"
    assert items[0].entity == "ACME S.A."
    assert items[0].final_line.startswith("e.")


def test_multiple_entities_same_section() -> None:
    splitter = ItemSplitter(PROFILE)
    splitter.feed_page(0, [
        make_block(make_span("SOCIEDADES", 2)),
        make_block(make_span("ACME S.A.", 4)),
        make_block(make_span("Texto ACME.", None)),
        make_block(make_span("e. 27/04/2026 N° 1/26 v. 27/04/2026", None)),
        make_block(make_span("GLOBEX S.A.", 4)),
        make_block(make_span("Texto Globex.", None)),
        make_block(make_span("e. 27/04/2026 N° 2/26 v. 27/04/2026", None)),
    ])
    items = splitter.finish()
    assert len(items) == 2
    assert items[0].part == items[1].part == "SOCIEDADES"
    assert items[0].entity == "ACME S.A."
    assert items[1].entity == "GLOBEX S.A."


# ─── H3 handling ─────────────────────────────────────────────────────────────


def test_h3_as_subsection() -> None:
    splitter = ItemSplitter(PROFILE)
    splitter.feed_page(0, [
        make_block(make_span("SOCIEDADES", 2)),
        make_block(make_span("CONSTITUCIÓN", 3)),
        make_block(make_span("EMPRESA S.A.", 4)),
        make_block(make_span("Texto.", None)),
        make_block(make_span("e. 27/04/2026 N° 3/26 v. 27/04/2026", None)),
    ])
    items = splitter.finish()
    assert len(items) == 1
    assert items[0].part == "SOCIEDADES"
    assert items[0].subpart == "CONSTITUCIÓN"


def test_h3_promoted_to_h2() -> None:
    splitter = ItemSplitter(PROFILE)
    splitter.feed_page(0, [
        make_block(make_span("PRIMERA SECCIÓN", 2)),
        make_block(make_span("PARTIDOS POLÍTICOS", 3)),
        make_block(make_span("PARTIDO VERDE", 4)),
        make_block(make_span("Texto.", None)),
        make_block(make_span("e. 27/04/2026 N° 4/26 v. 27/04/2026", None)),
    ])
    items = splitter.finish()
    assert len(items) == 1
    assert items[0].part == "PARTIDOS POLÍTICOS"
    assert items[0].subpart is None


def test_h3_promotion_is_case_insensitive() -> None:
    splitter = ItemSplitter(PROFILE)
    splitter.feed_page(0, [
        make_block(make_span("PRIMERA SECCIÓN", 2)),
        make_block(make_span("partidos políticos", 3)),
        make_block(make_span("PARTIDO VERDE", 4)),
        make_block(make_span("Texto.", None)),
        make_block(make_span("e. 27/04/2026 N° 5/26 v. 27/04/2026", None)),
    ])
    items = splitter.finish()
    assert items[0].part == "partidos políticos"
    assert items[0].subpart is None


# ─── Edge cases ───────────────────────────────────────────────────────────────


def test_entity_without_body_is_dropped() -> None:
    splitter = ItemSplitter(PROFILE)
    # Distinct y positions so the two H4s are not treated as a multiline
    # title continuation (same-bbox fixtures would merge under the 20pt rule).
    splitter.feed_page(0, [
        make_block(make_span_at("SOCIEDADES", 2, 0)),
        make_block(make_span_at("VACÍA S.A.", 4, 30)),
        make_block(make_span_at("OTRA S.A.", 4, 80)),
        make_block(make_span_at("Texto.", None, 100)),
        make_block(make_span_at("e. 27/04/2026 N° 6/26 v. 27/04/2026", None, 120)),
    ])
    items = splitter.finish()
    assert len(items) == 1
    assert items[0].entity == "OTRA S.A."


def test_body_without_entity_is_ignored() -> None:
    splitter = ItemSplitter(PROFILE)
    splitter.feed_page(0, [
        make_block(make_span("SOCIEDADES", 2)),
        make_block(make_span("Texto sin entidad.", None)),
        make_block(make_span("ACME S.A.", 4)),
        make_block(make_span("Texto ACME.", None)),
        make_block(make_span("e. 27/04/2026 N° 7/26 v. 27/04/2026", None)),
    ])
    items = splitter.finish()
    assert len(items) == 1
    assert "sin entidad" not in items[0].body


def test_no_items_without_feed() -> None:
    splitter = ItemSplitter(PROFILE)
    assert splitter.finish() == []


# ─── Page tracking ────────────────────────────────────────────────────────────


def test_page_numbers_tracked_across_pages() -> None:
    splitter = ItemSplitter(PROFILE)
    splitter.feed_page(3, [
        make_block(make_span("SOCIEDADES", 2)),
        make_block(make_span("EMPRESA S.A.", 4)),
        make_block(make_span("Primera línea.", None)),
    ])
    splitter.feed_page(4, [
        make_block(make_span("Segunda línea.", None)),
        make_block(make_span("e. 27/04/2026 N° 8/26 v. 27/04/2026", None)),
    ])
    items = splitter.finish()
    assert len(items) == 1
    assert items[0].from_page == 3
    assert items[0].to_page == 4


# ─── final_line extraction ────────────────────────────────────────────────────


def test_final_line_auto_extracted() -> None:
    splitter = ItemSplitter(PROFILE)
    splitter.feed_page(0, [
        make_block(make_span("SOCIEDADES", 2)),
        make_block(make_span("ACME S.A.", 4)),
        make_block(make_span("Texto.", None)),
        make_block(make_span("e. 27/04/2026 N° 9/26 v. 27/04/2026", None)),
    ])
    items = splitter.finish()
    assert "e." not in items[0].body
    assert items[0].final_line == "e. 27/04/2026 N° 9/26 v. 27/04/2026"


def test_body_without_final_line() -> None:
    splitter = ItemSplitter(PROFILE)
    splitter.feed_page(0, [
        make_block(make_span("SOCIEDADES", 2)),
        make_block(make_span("ACME S.A.", 4)),
        make_block(make_span("Texto sin línea final.", None)),
    ])
    items = splitter.finish()
    assert len(items) == 1
    assert items[0].final_line == ""
    assert "Texto sin línea final." in items[0].body


# ─── New mechanisms (ported from boletin/pdf_to_items.py) ─────────────────────


def _bbox(y0: float, y1: float | None = None) -> pymupdf.Rect:
    if y1 is None:
        y1 = y0 + 12
    return pymupdf.Rect(0, y0, 100, y1)


def make_span_at(
    text: str, header_level: int | None, y0: float, y1: float | None = None
) -> TextSpan:
    return TextSpan(
        font="BodyFont",
        size=10.0,
        color=0,
        text=text,
        ascender=1.0,
        descender=0.1,
        origin=(0.0, y0),
        bbox=_bbox(y0, y1),
        header_level=header_level,
    )


def test_entity_pattern_opens_item_without_header() -> None:
    profile = StyleProfile(
        headers={},
        default_section="JUDICIALES",
        entity_pattern=re.compile(r"^POR\s+\d+\s+DIAS", re.IGNORECASE),
    )
    splitter = ItemSplitter(profile)
    splitter.feed_page(0, [
        make_block(make_span("POR 5 DIAS - Juzgado Civil", None)),
        make_block(make_span("Cuerpo del edicto.", None)),
    ])
    items = splitter.finish()
    assert len(items) == 1
    assert items[0].part == "JUDICIALES"
    assert items[0].entity.startswith("POR 5 DIAS")
    assert "Cuerpo del edicto." in items[0].body


def test_footer_pattern_closes_and_implicitly_opens_next() -> None:
    profile = StyleProfile(
        headers={},
        default_section="JUDICIALES",
        footer_pattern=re.compile(r"^\d+\s+dias?\s*-\s*N", re.IGNORECASE),
    )
    splitter = ItemSplitter(profile)
    splitter.feed_page(0, [
        make_block(make_span("Primer aviso judicial largo.", None)),
        make_block(make_span("1 dias - N° 123 - BOE", None)),
        make_block(make_span("Segundo aviso judicial.", None)),
        make_block(make_span("2 dias - N° 456 - BOE", None)),
    ])
    items = splitter.finish()
    assert len(items) == 2
    assert items[0].final_line.startswith("1 dias")
    assert "Primer aviso" in items[0].body
    assert items[1].final_line.startswith("2 dias")
    assert "Segundo aviso" in items[1].body


def test_entity_exclude_pattern_keeps_h4_as_body() -> None:
    profile = StyleProfile(
        headers={
            2: HeaderStyle(font="H2Font", size=24.0, color=0),
            4: HeaderStyle(font="H4Font", size=14.0, color=0),
        },
        entity_exclude_pattern=re.compile(r".*:\s*\Z"),
    )
    splitter = ItemSplitter(profile)
    splitter.feed_page(0, [
        make_block(make_span("CONTRATOS", 2)),
        make_block(make_span("SAPAC S.A.", 4)),
        make_block(make_span("Localidad:", 4)),  # shares H4 style — must NOT open item
        make_block(make_span("Neuquén", None)),
        make_block(make_span("1p 19-05-26", None)),
    ])
    items = splitter.finish()
    assert len(items) == 1
    assert items[0].entity == "SAPAC S.A."
    assert "Localidad:" in items[0].body


def test_entity_from_body_pattern_replaces_placeholder() -> None:
    profile = StyleProfile(
        headers={},
        default_section="GBA",
        entity_pattern=re.compile(r"^POR\s+\d+\s+DIAS", re.IGNORECASE),
        entity_from_body_pattern=re.compile(
            r"autos\s*:?\s*[\"']([^\"']+)[\"']", re.IGNORECASE
        ),
    )
    splitter = ItemSplitter(profile)
    splitter.feed_page(0, [
        make_block(make_span("POR 3 DIAS - placeholder truncado", None)),
        make_block(make_span('En autos: "PEREZ C/ GOMEZ S/ DAÑOS"', None)),
    ])
    items = splitter.finish()
    assert len(items) == 1
    assert items[0].entity == "PEREZ C/ GOMEZ S/ DAÑOS"


def test_final_line_pattern_window_and_length_guardrail() -> None:
    profile = StyleProfile(
        headers={
            2: HeaderStyle(font="H2Font", size=24.0, color=0),
            4: HeaderStyle(font="H4Font", size=14.0, color=0),
        },
        final_line_pattern=re.compile(r"^FDO\.?:?\s", re.IGNORECASE),
    )
    splitter = ItemSplitter(profile)
    splitter.feed_page(0, [
        make_block(make_span("NORMATIVA", 2)),
        make_block(make_span("DECRETO 1", 4)),
        make_block(make_span("Cuerpo del decreto.", None)),
        make_block(make_span("FDO.: Juan Perez, Ministro.", None)),
    ])
    items = splitter.finish()
    assert items[0].final_line.startswith("FDO.")
    assert "Cuerpo del decreto." in items[0].body
    assert "FDO." not in items[0].body


def test_final_line_pattern_one_line_item_does_not_empty_body() -> None:
    """Bug 3.3: matching the entire body must leave body intact, final_line=''."""
    profile = StyleProfile(
        headers={},
        default_section="X",
        entity_pattern=re.compile(r"^AVISO"),
        final_line_pattern=re.compile(r"^AVISO\b"),
    )
    splitter = ItemSplitter(profile)
    splitter.feed_page(0, [
        make_block(make_span("AVISO corto que matchea entero", None)),
    ])
    items = splitter.finish()
    assert len(items) == 1
    assert items[0].body == "AVISO corto que matchea entero"
    assert items[0].final_line == ""


def test_final_line_pattern_none_uses_nacion_fallback() -> None:
    """Rule 1.3: without final_line_pattern, schemas.py still extracts 'e. …'."""
    splitter = ItemSplitter(PROFILE)  # no final_line_pattern
    splitter.feed_page(0, [
        make_block(make_span("SOCIEDADES", 2)),
        make_block(make_span("ACME S.A.", 4)),
        make_block(make_span("Texto.", None)),
        make_block(make_span("e. 27/04/2026 N° 9/26 v. 27/04/2026", None)),
    ])
    items = splitter.finish()
    assert items[0].final_line.startswith("e.")
    # Also: constructing Item directly without final_line key still works.
    ad_hoc = Item(
        part="X",
        entity="Y",
        body="hola\ne. 1/1/2026 N° 1/26 v. 1/1/2026",
        from_page=0,
        to_page=0,
    )
    assert ad_hoc.final_line.startswith("e.")


def test_header_continuation_merges_multiline_title() -> None:
    profile = StyleProfile(
        headers={
            2: HeaderStyle(font="H2Font", size=24.0, color=0),
            4: HeaderStyle(font="H4Font", size=14.0, color=0),
        },
    )
    splitter = ItemSplitter(profile)
    splitter.feed_page(0, [
        make_block(make_span_at("SOCIEDADES", 2, 10, 22)),
        make_block(make_span_at("ANONIMAS", 2, 24, 36)),  # continuation (gap 2pt)
        make_block(make_span_at("ACME S.A.", 4, 50, 62)),
        make_block(make_span_at("Texto.", None, 70, 82)),
    ])
    items = splitter.finish()
    assert len(items) == 1
    assert items[0].part == "SOCIEDADES ANONIMAS"


def test_header_continuation_does_not_merge_distant_headers() -> None:
    profile = StyleProfile(
        headers={
            2: HeaderStyle(font="H2Font", size=24.0, color=0),
            4: HeaderStyle(font="H4Font", size=14.0, color=0),
        },
    )
    splitter = ItemSplitter(profile)
    splitter.feed_page(0, [
        make_block(make_span_at("CATEGORIA A", 2, 10, 22)),
        # gap > 20pt → distinct empty section, not a continuation
        make_block(make_span_at("CATEGORIA B", 2, 60, 72)),
        make_block(make_span_at("ACME S.A.", 4, 80, 92)),
        make_block(make_span_at("Texto.", None, 100, 112)),
    ])
    items = splitter.finish()
    assert len(items) == 1
    assert items[0].part == "CATEGORIA B"


def test_headers_list_of_alternate_styles() -> None:
    from gaceta.parser.profile import StyleProfile as SP

    profile = SP(
        headers={
            2: [
                HeaderStyle(font="FontA", size=24.0, color=0),
                HeaderStyle(font="FontB", size=18.0, color=1),
            ],
        },
    )
    assert profile.header_level_for("FontA", 24.0, 0) == 2
    assert profile.header_level_for("FontB", 18.0, 1) == 2
    assert profile.header_level_for("FontC", 12.0, 0) is None


def test_default_section_initializes_part_for_headerless_profile() -> None:
    """CABA-style: headers={} — without default_section, Item(part=None) would crash."""
    profile = StyleProfile(
        headers={},
        default_section="CABA",
        entity_pattern=re.compile(r"^DECRETO\s+N", re.IGNORECASE),
    )
    splitter = ItemSplitter(profile)
    splitter.feed_page(0, [
        make_block(make_span("DECRETO N° 1/26", None)),
        make_block(make_span("Texto del decreto.", None)),
    ])
    items = splitter.finish()
    assert len(items) == 1
    assert items[0].part == "CABA"
