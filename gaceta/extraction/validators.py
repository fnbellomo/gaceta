"""Verificación de citas literales: cada valor de texto (no enum) debe aparecer en el body."""

from __future__ import annotations

from typing import Any

from .rules import find_span
from .schemas import NON_LITERAL_KEYS


def ground(output: Any, body: str) -> dict[str, Any]:
    """Devuelve n_literal, n_grounded, rate, missing (paths) y spans {path: [ini, fin] | None}."""
    spans: dict[str, list[int] | None] = {}
    missing: list[str] = []

    def walk(x: Any, path: str) -> None:
        if isinstance(x, dict):
            for k, v in x.items():
                if k not in NON_LITERAL_KEYS:
                    walk(v, f"{path}.{k}" if path else k)
        elif isinstance(x, list):
            for i, v in enumerate(x):
                walk(v, f"{path}[{i}]")
        elif isinstance(x, str) and x.strip():
            sp = find_span(body, x.strip())
            spans[path] = sp
            if sp is None:
                missing.append(path)

    walk(output, "")
    n = len(spans)
    ok = n - len(missing)
    return {"n_literal": n, "n_grounded": ok, "rate": round(ok / n, 4) if n else None,
            "missing": missing, "spans": spans}


def missing_values(output: Any, g: dict[str, Any]) -> list[str]:
    """Valores (no paths) que no aparecen, para el mensaje de reintento."""
    vals = []
    for path in g["missing"]:
        cur: Any = output
        for tok in path.replace("]", "").replace("[", ".").split("."):
            cur = cur[int(tok)] if isinstance(cur, list) else cur.get(tok) if isinstance(cur, dict) else None
        if isinstance(cur, str):
            vals.append(cur)
    return vals
