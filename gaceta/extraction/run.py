"""Ejecución: live (agent.run) y batch (BatchModelRequests + PendingModelResponse).

Ambos caminos usan `build_agent` => mismas instrucciones, mismo schema de salida y misma
validación pydantic. Diferencia única: en batch no hay reintento por grounding.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import asdict, dataclass, field
from datetime import timedelta
from typing import Any

from pydantic_ai import ModelMessagesTypeAdapter, PendingModelResponse
from pydantic_ai.capabilities import BatchModelRequests
from pydantic_ai.models import Model

from .agents import ExtractionDeps, OutputMode, build_agent
from .jobs import JobStore, job_id
from .models import model_name
from .prompts import PROMPT_VERSION, format_prompt
from .rules import schema_key
from .schemas import SCHEMA_VERSION
from .validators import ground
from .variants import BASE, Variant


@dataclass
class ExtractionInput:
    item_id: str
    item_type: str  # tipo de ruteo (rules.classify)
    body: str
    meta: dict[str, Any] = field(default_factory=dict)  # provincia, seccion, fecha_boletin, part, entity


@dataclass
class ExtractionOutcome:
    item_id: str
    item_type: str
    schema_type: str
    model: str
    status: str  # ok | error | pending
    output: dict[str, Any] | None = None
    error: str | None = None
    usage: dict[str, Any] = field(default_factory=dict)
    cost_usd: float | None = None
    transient: bool = False  # error de red/5xx/429: conviene reintentar, no marcar como fallo
    grounding: dict[str, Any] | None = None
    schema_version: str = SCHEMA_VERSION
    prompt_version: str = PROMPT_VERSION
    output_mode: str = "native"
    mode: str = "live"

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def usage_dict(u: Any) -> dict[str, Any]:
    keys = ("input_tokens", "cache_read_tokens", "cache_write_tokens", "cache_write_1h_tokens", "output_tokens",
            "output_reasoning_tokens", "requests")
    return {k: getattr(u, k, None) for k in keys}


def _cost(u: Any) -> float | None:
    c = getattr(u, "cost", None)
    return float(c) if c is not None else None


class _Agents:
    """Cache de agentes por (schema_type) para un modelo y configuración dados."""

    def __init__(self, model: str | Model, output_mode: OutputMode, batching: BatchModelRequests | None,
                 pending: bool, model_settings: dict[str, Any] | None, variant: Variant = BASE) -> None:
        self.model, self.output_mode, self.batching, self.pending = model, output_mode, batching, pending
        self.model_settings, self.variant = model_settings, variant
        self._cache: dict[str, Any] = {}

    def get(self, item_type: str) -> Any:
        st = schema_key(item_type)
        if st not in self._cache:
            self._cache[st] = build_agent(st, self.model, batching=self.batching, pending=self.pending,
                                          output_mode=self.output_mode, model_settings=self.model_settings,
                                          variant=self.variant)
        return self._cache[st]


def _outcome(inp: ExtractionInput, model: str, result: Any, mode: str, output_mode: str,
             variant: Variant = BASE) -> ExtractionOutcome:
    st = schema_key(inp.item_type)
    oc = _outcome_base(inp, model, result, mode, output_mode, st, variant)
    oc.schema_version, oc.prompt_version = variant.schema_version, variant.prompt_version
    return oc


def _outcome_base(inp: ExtractionInput, model: str, result: Any, mode: str, output_mode: str, st: str,
                  variant: Variant) -> ExtractionOutcome:
    if isinstance(result, BaseException):
        return ExtractionOutcome(inp.item_id, inp.item_type, st, model, "error",
                                 error=f"{type(result).__name__}: {result}"[:2000], mode=mode, output_mode=output_mode,
                                 transient=_transient(result))
    u = result.usage
    if isinstance(result.output, PendingModelResponse):
        return ExtractionOutcome(inp.item_id, inp.item_type, st, model, "pending", usage=usage_dict(u),
                                 mode=mode, output_mode=output_mode)
    data = variant.clean(result.output.model_dump())
    return ExtractionOutcome(inp.item_id, inp.item_type, st, model, "ok", output=data, usage=usage_dict(u),
                             cost_usd=_cost(u), grounding=ground(data, inp.body), mode=mode, output_mode=output_mode)


async def extract_live(
    inputs: list[ExtractionInput],
    model: str | Model,
    *,
    concurrency: int = 8,
    output_mode: OutputMode = "native",
    grounding_retry: bool = True,
    model_settings: dict[str, Any] | None = None,
    min_interval_s: float = 0.0,
    variant: Variant = BASE,
) -> list[ExtractionOutcome]:
    """Extracción en tiempo real (pipeline diario). `min_interval_s` espacía requests (free tiers)."""
    agents = _Agents(model, output_mode, None, False, model_settings, variant)
    sem = asyncio.Semaphore(concurrency)
    name = model_name(model)
    lock = asyncio.Lock()

    async def one(inp: ExtractionInput) -> ExtractionOutcome:
        async with sem:
            if min_interval_s:
                async with lock:
                    await asyncio.sleep(min_interval_s)
            try:
                r = await agents.get(inp.item_type).run(
                    format_prompt(inp.item_type, inp.body, inp.meta),
                    deps=ExtractionDeps(inp.body, grounding_retry=grounding_retry))
            except Exception as e:  # noqa: BLE001 - un ítem que falla no frena al resto
                return _outcome(inp, name, e, "live", output_mode, variant)
            return _outcome(inp, name, r, "live", output_mode, variant)

    return list(await asyncio.gather(*(one(i) for i in inputs)))


def _row(run_id: str, inp: ExtractionInput, oc: ExtractionOutcome, messages_json: str | None) -> dict[str, Any]:
    return {"job_id": job_id(run_id, inp.item_id, oc.model), "run_id": run_id, "item_id": inp.item_id,
            "item_type": inp.item_type, "schema_type": oc.schema_type, "model": oc.model, "mode": oc.mode,
            "output_mode": oc.output_mode, "schema_version": oc.schema_version, "prompt_version": oc.prompt_version,
            "status": oc.status, "body": inp.body, "meta_json": inp.meta, "messages_json": messages_json,
            "output_json": oc.output, "error": oc.error, "usage_json": oc.usage, "cost_usd": oc.cost_usd,
            "grounding_json": oc.grounding}


def _transient(e: BaseException) -> bool:
    """Errores de red / 5xx / 429 al consultar el batch: el historial sigue pendiente."""
    name = type(e).__name__
    if any(k in name for k in ("Timeout", "Connection", "RateLimit", "InternalServer", "ServiceUnavailable")):
        return True
    status = getattr(e, "status_code", None)
    return isinstance(status, int) and (status == 429 or status >= 500)


def default_batching(max_requests: int = 10_000, max_wait_s: float = 10.0) -> BatchModelRequests:
    return BatchModelRequests(max_requests=max_requests, max_wait=timedelta(seconds=max_wait_s),
                              poll_interval=timedelta(seconds=30), max_poll_interval=timedelta(minutes=5))


async def submit_batch(
    inputs: list[ExtractionInput],
    model: str | Model,
    store: JobStore,
    run_id: str,
    *,
    output_mode: OutputMode = "native",
    batching: BatchModelRequests | None = None,
    model_settings: dict[str, Any] | None = None,
    variant: Variant = BASE,
) -> list[ExtractionOutcome]:
    """Envía todos los ítems en batch(es) del proveedor y guarda los historiales pendientes."""
    batching = batching or default_batching()
    agents = _Agents(model, output_mode, batching, True, model_settings, variant)
    name = model_name(model)
    inputs = sorted(inputs, key=lambda i: (schema_key(i.item_type), i.item_id))  # mismo tipo juntos => cache

    async def one(inp: ExtractionInput) -> Any:
        return await agents.get(inp.item_type).run(
            format_prompt(inp.item_type, inp.body, inp.meta), deps=ExtractionDeps(inp.body, grounding_retry=False))

    results = await asyncio.gather(*(one(i) for i in inputs), return_exceptions=True)
    out = []
    for inp, r in zip(inputs, results):
        oc = _outcome(inp, name, r, "batch", output_mode, variant)
        msgs = None if isinstance(r, BaseException) else r.all_messages_json().decode()
        store.upsert(_row(run_id, inp, oc, msgs))
        out.append(oc)
    return out


async def collect_batch(
    model: str | Model,
    store: JobStore,
    run_id: str | None,
    *,
    output_mode: OutputMode = "native",
    batching: BatchModelRequests | None = None,
    model_settings: dict[str, Any] | None = None,
    variant: Variant = BASE,
) -> list[ExtractionOutcome]:
    """Reanuda los historiales pendientes (de `run_id`, o de todos si es None)."""
    batching = batching or default_batching()
    agents = _Agents(model, output_mode, batching, True, model_settings, variant)
    name = model_name(model)
    rows = store.rows(run_id=run_id, model=name, status="pending")
    inputs = [ExtractionInput(r["item_id"], r["item_type"], r["body"] or "") for r in rows]

    async def one(inp: ExtractionInput, row: dict[str, Any]) -> Any:
        hist = ModelMessagesTypeAdapter.validate_json(row["messages_json"])
        return await agents.get(inp.item_type).run(message_history=hist,
                                                   deps=ExtractionDeps(inp.body, grounding_retry=False))

    results = await asyncio.gather(*(one(i, r) for i, r in zip(inputs, rows)), return_exceptions=True)
    out = []
    for inp, row, r in zip(inputs, rows, results):
        inp.meta = json.loads(row["meta_json"]) if row.get("meta_json") else {}
        oc = _outcome(inp, name, r, "batch", output_mode, variant)
        msgs = row["messages_json"] if isinstance(r, BaseException) else r.all_messages_json().decode()
        if oc.status == "error" and oc.transient:
            oc.status = "pending"  # error de red/5xx al chequear el batch: se reintenta el collect
        store.upsert(_row(row["run_id"], inp, oc, msgs))
        out.append(oc)
    return out
