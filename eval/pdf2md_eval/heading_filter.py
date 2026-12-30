"""Heading-depth heuristic to segment MinerU markdown into entity-level items
without a per-page LLM call.

Fase 1.5 (see results/fase1_findings.md) found MinerU over-segments 2-3x: it promotes
decree numbers, form labels ("Ejercicio: 2026", "CONSIDERANDO:"), and even ad banners
to markdown headings, at or mixed with the real entity-level headings. Gemini vision,
by contrast, reconstructed the correct hierarchy with a simple rule: the entity is the
heading depth used most consistently once you throw away those look-alikes. This
module formalizes that: filter out headings matching known look-alike patterns, then
take the deepest heading level still used more than once as the entity boundary.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$", re.MULTILINE)

# Patterns for "this is a sub-label inside an entity, not a new entity" - seeded from
# the concrete offenders named in fase1_findings.md's Fase 1.5 section. Extend this
# list (and note why in results/fase1_5_heading_filter.md) as more corpus pages surface
# new look-alikes - do not assume this list is exhaustive.
_SPURIOUS_PATTERNS = [
    re.compile(r"^decreto\s+\d+/\d+", re.IGNORECASE),
    re.compile(r"^resoluci[oó]n\s+\d+", re.IGNORECASE),
    re.compile(r"^resoluci[oó]n\s+n[°ºo.\s]*\d+", re.IGNORECASE),
    re.compile(r"^disposici[oó]n\s+\d+", re.IGNORECASE),
    re.compile(r"^ejercicio\s*:", re.IGNORECASE),
    re.compile(r"^expediente", re.IGNORECASE),
    re.compile(r"^considerando\s*:?\s*$", re.IGNORECASE),
    re.compile(r"^\d+\.\s*(adjudicar|resolver|disponer|declarar)", re.IGNORECASE),
    # Ad banners (optional leading ¿ / punctuation)
    re.compile(r"^¿?\s*(segu[ií]nos|sab[ií]as que|quer[eé]s|entr[aá]\s+a\s+www)", re.IGNORECASE),
    # Section / boilerplate labels MinerU promotes to headings
    re.compile(r"^(nuevos|anteriores)\s*$", re.IGNORECASE),
    re.compile(r"^partidos\s+pol", re.IGNORECASE),
    re.compile(r"^convocatorias", re.IGNORECASE),
    re.compile(r"^contratos\s+sobre", re.IGNORECASE),
    re.compile(r"^sociedades\s+an[oó]nimas\s*$", re.IGNORECASE),
    re.compile(r"^adjudicaciones\s*$", re.IGNORECASE),
    re.compile(r"^◢?\s*resoluciones\s*$", re.IGNORECASE),
    re.compile(r"^secci[oó]n\s+oficial", re.IGNORECASE),
    re.compile(r"^planta\s+permanente\s*$", re.IGNORECASE),
    re.compile(r"^licitaci[oó]n\s+p[uú]blica\s+\d+", re.IGNORECASE),
    re.compile(r"^ciudad de buenos aires", re.IGNORECASE),
    re.compile(r"^bs\.?\s*as\.", re.IGNORECASE),
    re.compile(r"resuelve:\s*$", re.IGNORECASE),
    re.compile(r"^en el ejercicio de las facultades", re.IGNORECASE),
    re.compile(r"^en ejercicio de las facultades", re.IGNORECASE),
    re.compile(r"^inst?ructivo\s*$", re.IGNORECASE),  # form labels incl. MinerU typo INSTUCTIVO
    # Locality-only labels in Córdoba multi-column asambleas (not entities)
    re.compile(r"^(cruz del eje|hernando)\s*$", re.IGNORECASE),
]


@dataclass(frozen=True)
class Heading:
    level: int
    text: str
    char_offset: int  # offset into the source markdown string, for slicing bodies


@dataclass(frozen=True)
class SegmentedItem:
    heading: Heading
    body: str


def parse_headings(markdown: str) -> list[Heading]:
    return [
        Heading(level=len(m.group(1)), text=m.group(2).strip(), char_offset=m.start())
        for m in _HEADING_RE.finditer(markdown)
    ]


def is_spurious(text: str) -> bool:
    stripped = text.strip()
    return any(p.search(stripped) for p in _SPURIOUS_PATTERNS)


def pick_entity_depth(headings: list[Heading]) -> int | None:
    """Deepest heading level that (a) isn't spurious and (b) appears more than once.

    Falls back to the deepest non-spurious level seen at all (even if it appears just
    once) if no level repeats - a one-entity page is legitimate.
    """
    real = [h for h in headings if not is_spurious(h.text)]
    if not real:
        return None
    from collections import Counter

    counts = Counter(h.level for h in real)
    repeated_levels = [level for level, n in counts.items() if n > 1]
    if repeated_levels:
        return max(repeated_levels)
    return max(h.level for h in real)


def segment(markdown: str) -> list[SegmentedItem]:
    """Split markdown into one SegmentedItem per entity-level heading."""
    headings = parse_headings(markdown)
    entity_depth = pick_entity_depth(headings)
    if entity_depth is None:
        return []

    entity_headings = [
        h for h in headings if h.level == entity_depth and not is_spurious(h.text)
    ]
    items = []
    for i, heading in enumerate(entity_headings):
        start = heading.char_offset
        end = (
            entity_headings[i + 1].char_offset
            if i + 1 < len(entity_headings)
            else len(markdown)
        )
        items.append(SegmentedItem(heading=heading, body=markdown[start:end]))
    return items


def count_items(markdown: str) -> int:
    items = segment(markdown)
    if items:
        return len(items)
    # Pages whose only headings are spurious (or that have no headings at all) are
    # still one entity if there is body text — common for fragment / requisitos pages.
    if markdown.strip():
        headings = parse_headings(markdown)
        if not headings or all(is_spurious(h.text) for h in headings):
            return 1
    return 0
