"""Append-only token/cost log for Gemini calls during this plan run.

Pricing (USD / 1M tokens, published for Gemini 3.6 Flash as of 2026-07):
  input  $1.50
  output $7.50

Usage from adapters/scripts:
  from pdf2md_eval.cost_log import record_usage
  record_usage(model=..., operation=..., input_tokens=..., output_tokens=..., ...)
"""

from __future__ import annotations

import json
import time
from pathlib import Path

LOG_PATH = Path(__file__).parent / "results" / "cost_log.jsonl"

# gemini-3.6-flash published rates
_RATES_PER_M = {
    "gemini-3.6-flash": {"input": 1.50, "output": 7.50},
    "gemini-3.5-flash-lite": {"input": 0.30, "output": 2.50},
    "gemini-2.5-flash": {"input": 0.30, "output": 2.50},  # fallback approx
}


def estimate_usd(model: str, input_tokens: int, output_tokens: int) -> float:
    rates = _RATES_PER_M.get(model, _RATES_PER_M["gemini-3.6-flash"])
    return (input_tokens / 1_000_000) * rates["input"] + (
        output_tokens / 1_000_000
    ) * rates["output"]


def record_usage(
    *,
    model: str,
    operation: str,
    input_tokens: int | None,
    output_tokens: int | None,
    page_id: str | None = None,
    extra: dict | None = None,
) -> dict:
    in_t = int(input_tokens or 0)
    out_t = int(output_tokens or 0)
    entry = {
        "ts": time.time(),
        "model": model,
        "operation": operation,
        "page_id": page_id,
        "input_tokens": in_t,
        "output_tokens": out_t,
        "usd_est": round(estimate_usd(model, in_t, out_t), 6),
        **(extra or {}),
    }
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with LOG_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def summarize() -> dict:
    if not LOG_PATH.exists():
        return {"calls": 0, "input_tokens": 0, "output_tokens": 0, "usd_est": 0.0}
    calls = []
    with LOG_PATH.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                calls.append(json.loads(line))
    return {
        "calls": len(calls),
        "input_tokens": sum(c["input_tokens"] for c in calls),
        "output_tokens": sum(c["output_tokens"] for c in calls),
        "usd_est": round(sum(c["usd_est"] for c in calls), 4),
        "by_operation": _by(calls, "operation"),
    }


def _by(calls: list[dict], key: str) -> dict:
    out: dict[str, dict] = {}
    for c in calls:
        k = str(c.get(key) or "unknown")
        bucket = out.setdefault(k, {"calls": 0, "input_tokens": 0, "output_tokens": 0, "usd_est": 0.0})
        bucket["calls"] += 1
        bucket["input_tokens"] += c["input_tokens"]
        bucket["output_tokens"] += c["output_tokens"]
        bucket["usd_est"] = round(bucket["usd_est"] + c["usd_est"], 4)
    return out
