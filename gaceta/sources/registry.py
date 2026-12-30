"""Central registry of all Boletín Oficial sources."""

from __future__ import annotations

from gaceta.parser.profile import StyleProfile
from gaceta.scrapers.caba import CabaScraper
from gaceta.scrapers.cordoba import CordobaScraper
from gaceta.scrapers.gba import GbaScraper
from gaceta.scrapers.nacion import NacionScraper
from gaceta.scrapers.neuquen import NeuquenScraper

from . import caba, cordoba, gba, nacion, neuquen
from .config import SectionConfig, SourceConfig

_SOURCES: dict[str, SourceConfig] | None = None


def _build_sources() -> dict[str, SourceConfig]:
    return {
        "nacion": SourceConfig(
            provincia="nacion",
            base_url=nacion.BASE_URL,
            scraper=NacionScraper,
            sections=nacion.SECTIONS,
        ),
        "caba": SourceConfig(
            provincia="caba",
            base_url=caba.BASE_URL,
            scraper=CabaScraper,
            sections=caba.SECTIONS,
        ),
        "gba": SourceConfig(
            provincia="gba",
            base_url=gba.BASE_URL,
            list_url=gba.LIST_URL,
            scraper=GbaScraper,
            sections=gba.SECTIONS,
        ),
        "cordoba": SourceConfig(
            provincia="cordoba",
            base_url=cordoba.BASE_URL,
            scraper=CordobaScraper,
            sections=cordoba.SECTIONS,
        ),
        "neuquen": SourceConfig(
            provincia="neuquen",
            base_url=neuquen.BASE_URL,
            list_url=neuquen.LIST_URL,
            scraper=NeuquenScraper,
            sections=neuquen.SECTIONS,
        ),
    }


def all_sources() -> dict[str, SourceConfig]:
    global _SOURCES
    if _SOURCES is None:
        _SOURCES = _build_sources()
    return _SOURCES


def get_source(provincia: str) -> SourceConfig | None:
    return all_sources().get(provincia)


def get_section(provincia: str, seccion: str) -> SectionConfig | None:
    source = get_source(provincia)
    if source is None:
        return None
    return source.sections.get(seccion)


def style_profiles() -> dict[tuple[str, str], StyleProfile]:
    """(provincia, seccion) → StyleProfile for calibrated sections only."""
    profiles: dict[tuple[str, str], StyleProfile] = {}
    for provincia, source in all_sources().items():
        for seccion, section in source.sections.items():
            if section.style is not None:
                profiles[(provincia, seccion)] = section.style
    return profiles

