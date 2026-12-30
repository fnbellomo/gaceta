"""
Province source configuration: URLs, PDF style profiles, scrapers.

Public API::

    from gaceta.sources import get_source, style_profiles
    from gaceta.sources.nacion import PRIMERA, SEGUNDA, TERCERA
"""

from .config import SectionConfig, SourceConfig
from .registry import all_sources, get_section, get_source, style_profiles

__all__ = [
    "SectionConfig",
    "SourceConfig",
    "all_sources",
    "get_section",
    "get_source",
    "style_profiles",
]
