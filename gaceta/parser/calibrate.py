"""
Heuristic assistant for bootstrapping a StyleProfile from a sample PDF.

Calibrating a new source today means a human reads inspect_styles() output top to
bottom and eyeballs which (font, size, color) rows look like headers. This formalizes
that judgment call - dominant body text is whichever style has by far the most spans;
anything bigger than that, or same-size-but-bold, is a header candidate; candidates
get ranked by size and rarity. It does not replace visual review with render_bbox()
(same-size levels like a document where H3/H4 share one font size can't be told apart
from style stats alone - see ProfileSuggestion.confidence) - it narrows "every style in
the document" down to a short, ranked list ready to review before promoting into
sources/{provincia}.py.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pandas as pd

from .parser import inspect_styles
from .profile import HeaderStyle

_BOLD_NAME_RE = re.compile(r"(bold|black|heavy|-bd|semibold|extrabold)", re.IGNORECASE)

_LEVELS = (2, 3, 4)
MAX_SIZE_MULTIPLE = 4.0


def _is_bold_name(font: str) -> bool:
    return bool(_BOLD_NAME_RE.search(font))


def rank_header_candidates(styles: pd.DataFrame) -> pd.DataFrame:
    """
    Annotate inspect_styles() output with a header_score, best-guess-first.

    Pure function over the DataFrame - no PDF I/O - so it's unit-testable with
    synthetic style tables (see tests/test_calibrate.py).

    Body-text baseline = the style with the most spans (real documents have far more
    body spans than header spans, so this is reliable). Everything bigger than that,
    or same-size-but-bold-named, is a candidate; score rewards size above body,
    boldness, and rarity (few spans = more header-like). Non-candidates score 0.0 and
    sort to the bottom; the body baseline itself scores -1.0 so it always sorts last.

    page_count matters as much as rarity: a style seen on only 1 sampled page is
    penalized, because it's often a one-off cover/masthead/index element rather than
    a genuinely recurring header (found empirically: Nacion primera's cover page uses
    a 30.8pt style for a table-of-contents list that would otherwise outscore the
    real, page-recurring 30.0pt section-divider style used from page 3 onward).

    Candidates far larger than body text (more than MAX_SIZE_MULTIPLE times) are
    excluded outright regardless of page_count: found empirically on a GBA sample
    where a 105pt "SECCION OFICIAL" cover masthead legitimately repeats across 2
    pages (so the page_count penalty alone didn't catch it) but is obviously not part
    of the 3-level header hierarchy ItemSplitter cares about - real header levels seen
    so far across Nacion/GBA/Cordoba top out around 30pt.
    """
    if styles.empty:
        raise ValueError("no styles to rank - inspect_styles() returned an empty table")

    df = styles.copy()
    if "page_count" not in df.columns:
        df["page_count"] = 2  # neutral fallback for callers without page tracking
    body_idx = df["span_count"].idxmax()
    body_size = df.loc[body_idx, "size"]
    max_candidate_size = body_size * MAX_SIZE_MULTIPLE
    df["is_body_baseline"] = df.index == body_idx
    df["is_bold_name"] = df["font"].apply(_is_bold_name)
    df["size_delta"] = df["size"] - body_size

    total_spans = df["span_count"].sum()

    def score(row: pd.Series) -> float:
        if row["is_body_baseline"]:
            return -1.0
        if row["size"] > max_candidate_size:
            return 0.0
        if row["size_delta"] <= 0 and not row["is_bold_name"]:
            return 0.0
        size_component = max(float(row["size_delta"]), 0.0)
        bold_bonus = 2.0 if row["is_bold_name"] else 0.0
        rarity = 1.0 - (float(row["span_count"]) / float(total_spans))
        page_bonus = min(float(row["page_count"]), 5.0) / 5.0 * 3.0
        raw_score = size_component + bold_bonus + rarity * 5.0 + page_bonus
        # multiplicative, not additive: a one-off cover/masthead element can be
        # arbitrarily large, so a fixed penalty could still lose to it on sheer size.
        # Heavily discount rather than zero it out - a genuinely rare header can
        # legitimately appear on just 1 page in a small sample.
        one_page_discount = 0.15 if int(row["page_count"]) <= 1 else 1.0
        return float(raw_score * one_page_discount)

    df["header_score"] = df.apply(score, axis=1)
    return df.sort_values("header_score", ascending=False).reset_index(drop=True)


@dataclass
class ProfileSuggestion:
    """Candidate StyleProfile headers, with confidence and alternates per level."""

    headers: dict[int, HeaderStyle]
    confidence: dict[int, str] = field(default_factory=dict)  # "high" | "low"
    alternates: dict[int, list[dict[str, Any]]] = field(default_factory=dict)
    body_baseline: dict[str, Any] = field(default_factory=dict)
    ranked: pd.DataFrame = field(default_factory=pd.DataFrame)

    def to_code(self, name: str = "SUGGESTED") -> str:
        """Ready-to-paste Python for sources/{provincia}.py. Review low-confidence
        levels against render_bbox() before committing - see the module docstring."""
        lines = [f"{name} = StyleProfile(", "    headers={"]
        for level in sorted(self.headers):
            style = self.headers[level]
            note = ""
            if self.confidence.get(level) == "low":
                alts = self.alternates.get(level, [])
                alt_note = f", {len(alts)} alternate(s) considered" if alts else ""
                note = f"  # LOW CONFIDENCE - review render_bbox(){alt_note}"
            lines.append(
                f'        {level}: HeaderStyle(font="{style.font}", '
                f"size={style.size}, color={style.color}),{note}"
            )
        lines.append("    },")
        lines.append(")")
        return "\n".join(lines)


def build_suggestion(ranked: pd.DataFrame) -> ProfileSuggestion:
    """
    Assign header levels 2/3/4 from a ranked candidate table (see rank_header_candidates).

    Distinct candidate sizes are assigned to levels by descending best header_score
    within each size group - NOT by raw size - so a smaller-but-clearly-recurring
    style (e.g. a genuine 30.0pt section divider) outranks a larger one-off cover
    element (e.g. a 30.8pt table-of-contents style with page_count=1). When two or
    more candidates share a size (e.g. a source using the same point size for H3 and
    H4, distinguished only by font weight - this happens in the wild, see
    gaceta.sources.nacion.PRIMERA where H3 and H4 are both 14.0pt), they're assigned
    to consecutive levels in score order but both marked confidence="low" since style
    stats alone can't tell them apart - only document order/co-occurrence could, which
    this heuristic doesn't attempt. Review those with render_bbox() before trusting them.
    """
    body_rows = ranked[ranked["is_body_baseline"]]
    if body_rows.empty:
        raise ValueError(
            "ranked table has no body baseline - did it come from rank_header_candidates()?"
        )
    body_row = body_rows.iloc[0]

    candidates = ranked[ranked["header_score"] > 0].reset_index(drop=True)
    if candidates.empty:
        raise ValueError("no header candidates found above the body-text baseline")

    size_groups = {
        float(size): group.sort_values("header_score", ascending=False)
        for size, group in candidates.groupby("size")
    }
    ordered_sizes = sorted(
        size_groups, key=lambda size: size_groups[size]["header_score"].max(), reverse=True
    )

    remaining_levels = list(_LEVELS)
    headers: dict[int, HeaderStyle] = {}
    confidence: dict[int, str] = {}
    alternates: dict[int, list[dict[str, Any]]] = {}

    for size in ordered_sizes:
        if not remaining_levels:
            break
        group = size_groups[size]
        unambiguous = len(group) == 1 or len(remaining_levels) == 1
        for _, row in group.iterrows():
            if not remaining_levels:
                break
            level = remaining_levels.pop(0)
            headers[level] = HeaderStyle(
                font=row["font"], size=float(row["size"]), color=int(row["color"])
            )
            if unambiguous:
                confidence[level] = "high"
                alternates[level] = group.iloc[1:].to_dict("records") if len(group) > 1 else []
            else:
                confidence[level] = "low"
                alternates[level] = []

    return ProfileSuggestion(
        headers=headers,
        confidence=confidence,
        alternates=alternates,
        body_baseline=body_row.to_dict(),
        ranked=ranked,
    )


def suggest_profile(pdf: str | Path, pages: list[int] | None = None) -> ProfileSuggestion:
    """Convenience wrapper: inspect_styles() -> rank_header_candidates() -> build_suggestion()."""
    styles = inspect_styles(pdf, pages)
    ranked = rank_header_candidates(styles)
    return build_suggestion(ranked)
