"""Helpers compartidos de la suite."""

from __future__ import annotations

from pathlib import Path

import pytest


def require_fixture(path: str | Path) -> Path:
    """Skip the test when a published-out fixture (or live PDF) is missing."""
    fixture = Path(path)
    if not fixture.is_file():
        pytest.skip(f"fixture no incluido: {fixture.name}")
    return fixture
