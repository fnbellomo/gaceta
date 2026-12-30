"""Clave de contenido para no pagar dos veces el mismo aviso.

Los boletines republican el mismo aviso varios días (edictos 2-5 días, convocatorias 5,
licitaciones 2+). El texto es idéntico salvo la marca de publicación ("nov. 26 v. dic. 2",
"e. 24/11/2026 N° 9/26 v. 26/11/2026", "POR 3 DÍAS") y los cortes de línea del PDF.

La clave es conservadora: solo ignora espacios, puntuación, mayúsculas y esa marca. Un número,
nombre o fecha distinto en el cuerpo da otra clave. Incluye `entity` y el tipo porque en
Nación segunda la razón social va en `entity`, no en el cuerpo.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata

_MES = r"(?:ene|feb|mar|abr|may|jun|jul|ago|sep|set|oct|nov|dic)[a-z]*\.?"
# Marca de publicación, solo al final del cuerpo y de largo acotado.
_STAMP_E = re.compile(r"\be\.\s*\d{1,2}/\d{1,2}/\d{2,4}\b.{0,80}$", re.IGNORECASE | re.DOTALL)
_STAMP_MES = re.compile(rf"\b{_MES}\s*\d{{1,2}}\s*(?:v\.|/)\s*(?:{_MES}\s*)?\d{{1,2}}\s*\.?\s*$", re.IGNORECASE)
_POR_DIAS = re.compile(r"^\s*(?:\S+\s+){0,3}?por\s+(?:\d+|un|dos|tres|cuatro|cinco)\s+d[ií]as?\b", re.IGNORECASE)
_SOFT_HYPHEN = re.compile("\u00ad\\s*")
_NOT_ALNUM = re.compile(r"[\W_]+")


def _norm(text: str) -> str:
    text = _SOFT_HYPHEN.sub("", text)
    text = "".join(c for c in unicodedata.normalize("NFD", text) if not unicodedata.combining(c))
    return _NOT_ALNUM.sub("", text.lower())


def strip_publication_stamp(body: str) -> str:
    body = _STAMP_E.sub("", body.rstrip())
    body = _STAMP_MES.sub("", body.rstrip())
    return _POR_DIAS.sub("", body)


def content_key(provincia: str, item_type: str, entity: str | None, body: str | None) -> str | None:
    """sha1 del aviso normalizado; None si no hay cuerpo (nunca se deduplica)."""
    norm_body = _norm(strip_publication_stamp(body or ""))
    if not norm_body:
        return None
    raw = "\x1f".join((provincia, item_type, _norm(entity or ""), norm_body))
    return hashlib.sha1(raw.encode()).hexdigest()
