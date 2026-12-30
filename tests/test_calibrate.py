"""
Unit tests for the heuristic calibration assistant (gaceta.parser.calibrate).

All tests build a synthetic styles DataFrame matching inspect_styles() output shape -
no PDF files needed, same philosophy as test_split.py.
"""

import pandas as pd
import pytest

from gaceta.parser.calibrate import build_suggestion, rank_header_candidates


def make_styles(rows: list[dict]) -> pd.DataFrame:
    defaults = {
        "hex_color": "#000000",
        "total_area": 100.0,
        "avg_width": 50.0,
        "example": "x",
        "page_count": 3,
    }
    return pd.DataFrame([{**defaults, **row} for row in rows])


BODY = {
    "font": "BodyFont",
    "size": 10.0,
    "color": 0,
    "span_count": 5000,
    "page_count": 5,
    "example": "body text",
}


def test_rank_identifies_body_baseline() -> None:
    styles = make_styles(
        [
            BODY,
            {
                "font": "HeaderFont-Bold",
                "size": 20.0,
                "color": 0,
                "span_count": 10,
                "example": "TITULO",
            },
        ]
    )
    ranked = rank_header_candidates(styles)
    body_row = ranked[ranked["is_body_baseline"]].iloc[0]
    assert body_row["font"] == "BodyFont"
    header_row = ranked[~ranked["is_body_baseline"]].iloc[0]
    assert header_row["header_score"] > 0


def test_rank_raises_on_empty() -> None:
    with pytest.raises(ValueError, match="no styles"):
        rank_header_candidates(pd.DataFrame())


def test_build_suggestion_clear_case_assigns_levels_by_size() -> None:
    styles = make_styles(
        [
            BODY,
            {"font": "H2Font-Bold", "size": 28.0, "color": 0, "span_count": 5, "example": "PARTE"},
            {
                "font": "H3Font-Bold",
                "size": 18.0,
                "color": 0,
                "span_count": 15,
                "example": "SUBPARTE",
            },
            {
                "font": "H4Font-Bold",
                "size": 14.0,
                "color": 0,
                "span_count": 40,
                "example": "ENTIDAD",
            },
        ]
    )
    ranked = rank_header_candidates(styles)
    suggestion = build_suggestion(ranked)

    assert suggestion.headers[2].font == "H2Font-Bold"
    assert suggestion.headers[3].font == "H3Font-Bold"
    assert suggestion.headers[4].font == "H4Font-Bold"
    assert suggestion.confidence == {2: "high", 3: "high", 4: "high"}


def test_build_suggestion_flags_same_size_ambiguity() -> None:
    # Mirrors gaceta.sources.nacion.PRIMERA in the wild: H3 and H4 are both 14.0pt,
    # distinguished only by font weight variant - style stats alone can't order them.
    styles = make_styles(
        [
            BODY,
            {"font": "H2Font-Bold", "size": 28.0, "color": 0, "span_count": 5, "example": "PARTE"},
            {
                "font": "H3Font-BoldCn",
                "size": 14.0,
                "color": 0,
                "span_count": 12,
                "example": "SUBPARTE",
            },
            {
                "font": "H4Font-Bold",
                "size": 14.0,
                "color": 0,
                "span_count": 40,
                "example": "ENTIDAD",
            },
        ]
    )
    ranked = rank_header_candidates(styles)
    suggestion = build_suggestion(ranked)

    assert suggestion.confidence[2] == "high"
    assert suggestion.confidence[3] == "low"
    assert suggestion.confidence[4] == "low"
    # both same-size candidates were consumed, one per level, not duplicated
    assert {suggestion.headers[3].font, suggestion.headers[4].font} == {
        "H3Font-BoldCn",
        "H4Font-Bold",
    }


def test_build_suggestion_raises_when_no_candidates_above_body() -> None:
    styles = make_styles([BODY, {**BODY, "font": "BodyFontVariant", "span_count": 100}])
    ranked = rank_header_candidates(styles)
    with pytest.raises(ValueError, match="no header candidates"):
        build_suggestion(ranked)


def test_to_code_flags_low_confidence_only() -> None:
    styles = make_styles(
        [
            BODY,
            {"font": "H2Font-Bold", "size": 28.0, "color": 0, "span_count": 5, "example": "PARTE"},
            {
                "font": "H3Font-BoldCn",
                "size": 14.0,
                "color": 0,
                "span_count": 12,
                "example": "SUBPARTE",
            },
            {
                "font": "H4Font-Bold",
                "size": 14.0,
                "color": 0,
                "span_count": 40,
                "example": "ENTIDAD",
            },
        ]
    )
    suggestion = build_suggestion(rank_header_candidates(styles))
    code = suggestion.to_code(name="TEST_PROFILE")

    assert "TEST_PROFILE = StyleProfile(" in code
    lines_by_level = {2: None, 3: None, 4: None}
    for line in code.splitlines():
        for level in lines_by_level:
            if line.strip().startswith(f"{level}:"):
                lines_by_level[level] = line
    assert "LOW CONFIDENCE" not in (lines_by_level[2] or "")
    assert "LOW CONFIDENCE" in (lines_by_level[3] or "")
    assert "LOW CONFIDENCE" in (lines_by_level[4] or "")


def test_rank_prefers_recurring_style_over_one_off_cover_element() -> None:
    # Mirrors a real bug found calibrating gaceta.sources.nacion.PRIMERA: a cover-page
    # table-of-contents style (bigger, but page_count=1) would otherwise outscore the
    # genuine, page-recurring section-divider style used from page 3 onward.
    styles = make_styles(
        [
            BODY,
            {
                "font": "CoverFont-Bold",
                "size": 30.8,
                "color": 0,
                "span_count": 4,
                "page_count": 1,
                "example": "Tabla de contenidos",
            },
            {
                "font": "DividerFont-BoldCn",
                "size": 30.0,
                "color": 0,
                "span_count": 3,
                "page_count": 4,
                "example": "Decretos",
            },
        ]
    )
    ranked = rank_header_candidates(styles)
    top_candidate = ranked[~ranked["is_body_baseline"]].iloc[0]
    assert top_candidate["font"] == "DividerFont-BoldCn"


def test_rank_excludes_oversized_cover_masthead_even_if_it_recurs() -> None:
    # Mirrors a real bug found calibrating GBA: a 105pt "SECCION OFICIAL" cover
    # masthead legitimately repeats across 2 sampled pages (so page_count alone
    # doesn't catch it), but is obviously not part of the 3-level header hierarchy -
    # real header levels seen in practice top out around 30pt for ~8-10pt body text.
    styles = make_styles(
        [
            BODY,
            {
                "font": "MastheadFont-Bold",
                "size": 105.0,
                "color": 0,
                "span_count": 2,
                "page_count": 2,
                "example": "Oficial",
            },
            {
                "font": "RealHeaderFont-Bold",
                "size": 18.0,
                "color": 0,
                "span_count": 10,
                "page_count": 6,
                "example": "RESOLUCIONES",
            },
        ]
    )
    ranked = rank_header_candidates(styles)
    masthead_row = ranked[ranked["font"] == "MastheadFont-Bold"].iloc[0]
    assert masthead_row["header_score"] == 0.0
    top_candidate = ranked[~ranked["is_body_baseline"]].iloc[0]
    assert top_candidate["font"] == "RealHeaderFont-Bold"
