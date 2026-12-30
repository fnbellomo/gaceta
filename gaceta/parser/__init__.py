"""
gaceta.parser — PDF parsing layer for Argentine government bulletins.

Public API::

    from gaceta.parser import GacetaParser, inspect_styles, StyleProfile
    from gaceta.sources.nacion import SEGUNDA

    items = GacetaParser(SEGUNDA).split("boletin.pdf")
"""

from ._merge import MergingConfig
from .parser import GacetaParser, inspect_styles
from .profile import HeaderStyle, PageMargins, StyleProfile
from .schemas import Item

__all__ = [
    "GacetaParser",
    "HeaderStyle",
    "Item",
    "MergingConfig",
    "PageMargins",
    "StyleProfile",
    "inspect_styles",
]
