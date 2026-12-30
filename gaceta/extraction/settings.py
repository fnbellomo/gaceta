"""Configuración de la extracción del pipeline (modelo, modo, ritmo), por env o CLI.

    GACETA_EXTRACTION_MODEL         default 'google:gemini-3.5-flash-lite' (AI Studio, GEMINI_API_KEY)
    GACETA_EXTRACTION_MODE          'live' (default) | 'batch' (Batch API; luego `gaceta extract-collect`)
    GACETA_EXTRACTION_MIN_INTERVAL  segundos entre requests live (free tier: ~7.5)
    GACETA_EXTRACTION_GROUNDING_RETRY  '1' (default) | '0': reintento live si hay valores no literales
"""

from __future__ import annotations

import os
from dataclasses import dataclass, replace
from typing import Any, Literal

from pydantic_ai.models import Model

from .agents import OutputMode

DEFAULT_MODEL = "google:gemini-3.5-flash-lite"
ExtractionMode = Literal["live", "batch"]


@dataclass(frozen=True)
class ExtractionSettings:
    model: str | Model = DEFAULT_MODEL  # string 'proveedor:modelo' o un Model (tests)
    mode: ExtractionMode = "live"
    min_interval_s: float = 0.0
    grounding_retry: bool = True
    output_mode: OutputMode = "native"

    @classmethod
    def from_env(cls, **overrides: Any) -> ExtractionSettings:
        env = os.environ
        mode = env.get("GACETA_EXTRACTION_MODE", "live").strip().lower()
        if mode not in ("live", "batch"):
            raise ValueError(f"GACETA_EXTRACTION_MODE inválido: {mode!r} (live|batch)")
        base = cls(
            model=env.get("GACETA_EXTRACTION_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL,
            mode=mode,  # type: ignore[arg-type]
            min_interval_s=float(env.get("GACETA_EXTRACTION_MIN_INTERVAL", "0") or 0),
            grounding_retry=env.get("GACETA_EXTRACTION_GROUNDING_RETRY", "1").strip() not in ("0", "false", "no"),
        )
        return replace(base, **{k: v for k, v in overrides.items() if v is not None})
