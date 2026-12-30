"""Variantes versionadas de prompt/esquema (experimentos de calidad sin tocar el default).

Una `Variant` reemplaza instrucciones y/o modelos de salida por tipo de schema y define qué
campos auxiliares (p.ej. justificaciones `evidencia_*`) se eliminan antes de validar el
grounding y guardar. `BASE` es la producción actual (schema/prompt ex-1.1).

    v = Variant("v_desc", schema_version="ex-1.1+desc", payloads={**PAYLOADS, "licitacion": LicV})
    await extract_live(inputs, model, variant=v)
"""

from __future__ import annotations

import copy
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, ConfigDict, create_model
from pydantic.fields import FieldInfo

from .prompts import PROMPT_VERSION, instructions_for
from .schemas import PAYLOADS, SCHEMA_VERSION


@dataclass(frozen=True)
class Variant:
    name: str = "base"
    schema_version: str = SCHEMA_VERSION
    prompt_version: str = PROMPT_VERSION
    instructions: Callable[[str], str] = instructions_for
    payloads: Mapping[str, type[BaseModel]] = field(default_factory=lambda: dict(PAYLOADS))
    strip_prefixes: tuple[str, ...] = ()  # claves auxiliares a quitar del output (p.ej. 'evidencia_')

    def clean(self, data: Any) -> Any:
        """Quita recursivamente las claves auxiliares (justificaciones) del output."""
        if not self.strip_prefixes:
            return data
        if isinstance(data, dict):
            return {k: self.clean(v) for k, v in data.items() if not k.startswith(self.strip_prefixes)}
        if isinstance(data, list):
            return [self.clean(v) for v in data]
        return data


BASE = Variant()


def derive_model(
    model: type[BaseModel],
    *,
    name: str | None = None,
    desc: Mapping[str, str] | None = None,
    before: Mapping[str, tuple[str, Any, str]] | None = None,
    sub: Mapping[str, Any] | None = None,
) -> type[BaseModel]:
    """Copia `model` cambiando descripciones, tipos de campos o insertando campos antes de otros.

    - desc: {campo: nueva descripción}
    - before: {campo_existente: (campo_nuevo, anotación, descripción)} — el nuevo va ANTES
      (el orden del JSON schema es el orden de generación del modelo).
    - sub: {campo: nueva anotación} (p.ej. un sub-modelo derivado)
    Todos los campos quedan requeridos (sin defaults), igual que en schemas.py.
    """
    desc, before, sub = desc or {}, before or {}, sub or {}
    fields: dict[str, Any] = {}
    for fname, info in model.model_fields.items():
        if fname in before:
            new_name, ann, d = before[fname]
            fields[new_name] = (ann, FieldInfo(description=d))
        new_info = copy.copy(info)
        if fname in desc:
            new_info.description = desc[fname]
        ann = sub.get(fname, info.annotation)
        fields[fname] = (ann, new_info)
    unknown = (set(desc) | set(before) | set(sub)) - set(model.model_fields)
    if unknown:
        raise KeyError(f"{model.__name__}: campos inexistentes {sorted(unknown)}")
    return create_model(  # type: ignore[call-overload, no-any-return]
        name or model.__name__,
        __config__=ConfigDict(extra="forbid"),
        __doc__=model.__doc__,
        **fields,
    )
