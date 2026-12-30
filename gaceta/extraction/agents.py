"""Factory de agentes pydantic-ai: UN agente por (tipo de schema, modelo), igual para live y batch."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from pydantic_ai import Agent, ModelRetry, NativeOutput, PendingModelResponse, RunContext, ToolOutput
from pydantic_ai.capabilities import BatchModelRequests, Caching
from pydantic_ai.models import Model

from .models import caching_retention, resolve_model, settings_for
from .rules import schema_key
from .schemas import PAYLOADS
from .variants import BASE, Variant
from .validators import ground, missing_values

OutputMode = Literal["native", "tool", "auto"]


@dataclass
class ExtractionDeps:
    """Contexto por run. `grounding_retry=False` en batch: un reintento sería otro round-trip de horas."""

    body: str
    grounding_retry: bool = True
    min_grounding_rate: float = 0.9


def output_type_for(schema_type: str, mode: OutputMode, payloads: Any = None) -> Any:
    t = (payloads or PAYLOADS)[schema_type]
    if mode == "native":
        return NativeOutput(t, name=schema_type)
    if mode == "tool":
        return ToolOutput(t, name=f"extraer_{schema_type}")
    return t  # auto: pydantic-ai elige (Native si el modelo lo soporta y entra en los límites, si no Tool)


def build_agent(
    item_type: str,
    model: str | Model,
    *,
    batching: BatchModelRequests | None = None,
    pending: bool = False,
    output_mode: OutputMode = "native",
    model_settings: dict[str, Any] | None = None,
    variant: Variant = BASE,
) -> Agent[ExtractionDeps, Any]:
    """Agente de extracción para un tipo de ítem (de ruteo o de schema).

    - live: `await agent.run(format_prompt(...), deps=ExtractionDeps(body))`
    - batch: mismo agente con `batching=BatchModelRequests(...)` y `pending=True` (el run termina al
      enviar y devuelve PendingModelResponse; se reanuda con `message_history`).
    """
    st = schema_key(item_type)
    m = resolve_model(model)
    out: Any = output_type_for(st, output_mode, variant.payloads)
    if pending:
        out = [out, PendingModelResponse]
    caps: list[Any] = []
    if (ret := caching_retention(model)) is not None:
        caps.append(Caching(ret, messages=False))  # type: ignore[arg-type]  # solo prefijo estático
    if batching is not None:
        caps.append(batching)
    agent: Agent[ExtractionDeps, Any] = Agent(
        m,
        output_type=out,
        instructions=variant.instructions(st),
        deps_type=ExtractionDeps,
        model_settings=settings_for(model, model_settings),
        capabilities=caps,
        retries=1,
        name=f"extract_{st}" if variant.name == "base" else f"extract_{st}_{variant.name}",
    )

    @agent.output_validator
    def _grounding(ctx: RunContext[ExtractionDeps], value: Any) -> Any:
        if isinstance(value, PendingModelResponse) or not ctx.deps.grounding_retry:
            return value
        data = variant.clean(value.model_dump())
        g = ground(data, ctx.deps.body)
        if g["rate"] is not None and g["rate"] < ctx.deps.min_grounding_rate and ctx.retry < 1:
            vals = missing_values(data, g)[:10]
            raise ModelRetry(
                "Estos valores no aparecen textualmente en el ítem; copialos literal del texto o usá null: "
                + "; ".join(repr(v) for v in vals)
            )
        return value

    return agent
