"""Source configuration types for Boletin Oficial provinces."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from gaceta.parser.profile import StyleProfile
from gaceta.scrapers.base import BaseScraper


@dataclass(frozen=True)
class Era:
    """A past layout of a section: `style` applies to editions before `until`."""

    until: date  # exclusive
    style: StyleProfile
    # Looks at the PDF, when the day the layout changed is not known.
    applies: Callable[[Path], bool] | None = None


@dataclass(frozen=True)
class SectionConfig:
    """Per-section settings: PDF style profile and page range.

    LLM extraction is not configured here: every item goes through
    gaceta.extraction (rules.classify routes it to a schema or 'skip').
    """

    style: StyleProfile | None = None
    # 0-indexed, stop-exclusive Python range; None = entire PDF.
    page_range: range | None = None
    # Computes page_range per-PDF instead of a frozen constant. Takes priority
    # over `page_range` when set. Use for sources whose section boundaries
    # shift between editions (e.g. CABA's page count varies 500-800+ by day).
    page_range_detector: Callable[[Path], range] | None = None
    # Past layouts, oldest first. `style` covers everything from the last
    # `until` on.
    eras: tuple[Era, ...] = ()

    def __post_init__(self) -> None:
        untils = [era.until for era in self.eras]
        if untils != sorted(set(untils)):
            raise ValueError(f"eras desordenadas o repetidas: {untils}")

    def style_for(self, fecha: date, pdf: Path | None = None) -> StyleProfile | None:
        """Profile for an edition. Give `pdf` so an era with `applies` can check it."""
        for era in self.eras:
            if fecha < era.until:
                if pdf is not None and era.applies is not None and not era.applies(pdf):
                    continue
                return era.style
        return self.style


@dataclass(frozen=True)
class SourceConfig:
    """All configuration for one Boletin Oficial source (province)."""

    provincia: str
    base_url: str
    scraper: type[BaseScraper]
    sections: dict[str, SectionConfig] = field(default_factory=dict)
    list_url: str | None = None

    @property
    def secciones(self) -> list[str]:
        return list(self.sections.keys())
