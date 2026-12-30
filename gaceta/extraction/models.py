"""Resolución de modelos y settings por proveedor ("proveedor:modelo")."""

from __future__ import annotations

import os
from typing import Any, cast

from pydantic_ai.models import Model
from pydantic_ai.settings import ModelSettings

DEFAULT_MAX_TOKENS = 8000


def provider_of(model: str | Model) -> str:
    if isinstance(model, str):
        return model.partition(":")[0]
    return getattr(model, "system", "") or type(model).__name__.lower()


def model_name(model: str | Model) -> str:
    if isinstance(model, str):
        return model
    return f"{provider_of(model)}:{getattr(model, 'model_name', '?')}"


def resolve_model(model: str | Model) -> Model:
    """'anthropic:claude-haiku-5-5' | 'google:gemini-3.5-flash-lite' | 'google-vertex:...' | 'openai:gpt-6-luna'.

    Las claves se leen del entorno (ANTHROPIC_API_KEY, GEMINI_API_KEY, OPENAI_API_KEY); nunca se imprimen.
    'google:' usa la Gemini API (AI Studio), que es la que soporta batch; 'google-vertex:' / 'google-cloud:'
    usa Google Cloud (ex Vertex AI; GOOGLE_CLOUD_PROJECT / GOOGLE_CLOUD_LOCATION + ADC).
    """
    if not isinstance(model, str):
        return model
    provider, _, name = model.partition(":")
    if provider == "anthropic":
        from pydantic_ai.models.anthropic import AnthropicModel
        from pydantic_ai.providers.anthropic import AnthropicProvider

        return AnthropicModel(name, provider=AnthropicProvider())
    if provider in ("google", "google-gla"):
        from pydantic_ai.models.google import GoogleModel
        from pydantic_ai.providers.google import GoogleProvider

        key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        return GoogleModel(name, provider=GoogleProvider(api_key=key) if key else GoogleProvider())
    if provider in ("google-vertex", "google-cloud"):
        from pydantic_ai.models.google import GoogleModel
        from pydantic_ai.providers.google_cloud import GoogleCloudProvider

        return GoogleModel(name, provider=GoogleCloudProvider(
            project=os.environ.get("GOOGLE_CLOUD_PROJECT") or None,
            location=os.environ.get("GOOGLE_CLOUD_LOCATION") or "global",
        ))
    if provider == "openai":
        from pydantic_ai.models.openai import OpenAIResponsesModel
        from pydantic_ai.providers.openai import OpenAIProvider

        return OpenAIResponsesModel(name, provider=OpenAIProvider())
    from pydantic_ai.models import infer_model

    return infer_model(model)


def settings_for(model: str | Model, overrides: dict[str, Any] | None = None) -> ModelSettings:
    """Salida acotada y razonamiento bajo (el thinking se factura como salida)."""
    s: dict[str, Any] = {"max_tokens": DEFAULT_MAX_TOKENS}
    if provider_of(model) in ("anthropic", "google", "google-gla", "google-vertex", "google-cloud", "openai"):
        s["thinking"] = "low"
    s.update(overrides or {})
    return cast(ModelSettings, s)


def caching_retention(model: str | Model) -> str | bool | None:
    """Prompt caching explícito: Anthropic 1h (el prefijo se reusa en todo el batch); OpenAI implícito."""
    p = provider_of(model)
    if p == "anthropic":
        return "1h"
    if p == "openai":
        return True
    return None  # Gemini: caching implícito del proveedor, no creamos cachés explícitos
