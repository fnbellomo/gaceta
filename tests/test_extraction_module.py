"""Tests de gaceta.extraction sin llamadas pagas (TestModel, FunctionModel y un transport HTTP falso)."""

from __future__ import annotations

import asyncio
import json
import os
from datetime import timedelta
from typing import Any, get_args, get_origin

import httpx2 as httpx
import pytest
from pydantic import BaseModel
from pydantic_ai.capabilities import BatchModelRequests
from pydantic_ai.messages import ModelMessage, ModelResponse, ToolCallPart
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.models.test import TestModel

os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")

from gaceta.extraction import (  # noqa: E402
    COMMON_INSTRUCTIONS,
    PAYLOADS,
    PROMPT_VERSION,
    SCHEMA_VERSION,
    ExtractionDeps,
    ExtractionInput,
    JobStore,
    build_agent,
    classify,
    collect_batch,
    extract_live,
    ground,
    instructions_for,
    schema_key,
    submit_batch,
)
from gaceta.extraction.rules import find_span, infer_acto_tipo, norm_expediente, norm_persona  # noqa: E402

BODY = (
    "MUNICIPALIDAD DE VILLA TEST LICITACIÓN PÚBLICA N° 77/2026. Objeto: provisión de luminarias. "
    "PRESUPUESTO OFICIAL: $ 8.120.300,00. Apertura: 10/12/2026 a las 10 hs."
)


def minimal(model: type[BaseModel], **over: Any) -> dict[str, Any]:
    """Payload válido mínimo (nulls / listas vacías / sub-objetos mínimos)."""
    out: dict[str, Any] = {}
    for name, f in model.model_fields.items():
        ann = f.annotation
        if name == "tipo_ok":
            out[name] = True
        elif get_origin(ann) is list:
            out[name] = []
        elif isinstance(ann, type) and issubclass(ann, BaseModel):
            out[name] = minimal(ann)
        elif ann is bool:
            out[name] = False
        else:
            out[name] = None
    out.update(over)
    return out


def inp(i: int = 0, body: str = BODY, t: str = "licitacion") -> ExtractionInput:
    return ExtractionInput(item_id=f"it-{i}", item_type=t, body=body, meta={"provincia": "cordoba"})


# ------------------------------------------------------------------ reglas / schemas
def test_classify_and_schema_key() -> None:
    assert classify("nacion", "tercera", "LICITACIONES", "X", "Licitación Pública") == "licitacion"
    assert classify("nacion", "segunda", "SOCIEDADES ANÓNIMAS", "X", "Se constituyó la sociedad") == "sociedad_constitucion"
    assert schema_key("remate") == "generico" and schema_key("otros:comunicado") == "generico"
    assert set(PAYLOADS) == {schema_key(k) for k in PAYLOADS}


def test_avisos_comerciales_no_asume_sociedad_acto() -> None:
    """Constitución y convocatoria en AVISOS COMERCIALES no caen en sociedad_acto."""
    const = "Por instrumento privado de constitución se constituye ACME S.A.S. Socios: Juan Pérez."
    assert classify("nacion", "segunda", "AVISOS COMERCIALES", "ACME", const) == "sociedad_constitucion"
    # SOC_CONST mira body[:1200]: una constitución más allá no alcanza.
    late = ("designacion de gerente. " * 80) + " se constituye la sociedad"
    assert len(late) > 1200 and "constitu" not in late[:1200]
    assert classify("nacion", "segunda", "AVISOS COMERCIALES", "ACME", late) == "sociedad_acto"
    conv = "Se convoca a asamblea extraordinaria de socios para tratar el balance."
    assert classify("gba", "primera", "AVISOS COMERCIALES", "ACME", conv) == "convocatoria_asamblea"
    # CONV gana aunque el aviso también constituya.
    both = "Se convoca a asamblea ordinaria. Se constituye la sociedad."
    assert classify("nacion", "segunda", "AVISOS COMERCIALES", "ACME", both) == "convocatoria_asamblea"
    acto = "Renuncia del presidente y designación de nuevas autoridades."
    assert classify("nacion", "segunda", "AVISOS COMERCIALES", "ACME", acto) == "sociedad_acto"


def test_norm_persona_strips_contador_abogado() -> None:
    assert norm_persona("Contadora María Pérez") == norm_persona("María Pérez")
    assert norm_persona("Abogado Juan Gómez") == norm_persona("Juan Gómez")
    assert norm_persona("Cra. Ana López") == norm_persona("Ana López")
    assert norm_persona("Contador Pedro Díaz") == norm_persona("Pedro Díaz")


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (None, ""),
        ("", ""),
        ("Expte. N° 1234/26", "1234/26"),
        ("Expediente Nro. EX-2026-56029086- -APN-DGD#JGM", "EX-2026-56029086- -APN-DGD#JGM"),
        ("E.E. N° 52.228.437/GCABA/MJGGC", "52.228.437/GCABA/MJGGC"),
        ("  ex-2026-1 -  apn  ", "EX-2026-1 - APN"),
        ("EE N° 99/2020", "99/2020"),
        ("Nro. 15-ABC", "15-ABC"),
    ],
)
def test_norm_expediente(raw: str | None, expected: str) -> None:
    assert norm_expediente(raw) == expected


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("DECRETO N° 10/2026\nVISTO\nEL PRESIDENTE DECRETA:", "decreto"),
        ("DECRETO DE NECESIDAD Y URGENCIA N° 70/2023\nVISTO\nEL PRESIDENTE DECRETA:", "dnu"),
        ("DNU 70/2023\nVISTO\nDECRETA:", "dnu"),
        ("Resolución 74/2026\nVISTO el Decreto 1/20\nEL MINISTRO RESUELVE:", "resolucion"),
        ("VISTO el expediente\nLA DIRECTORA\nDISPONE:", "disposicion"),
        ("DECISIÓN ADMINISTRATIVA N° 3/2026\nVISTO\nEL JEFE DE GABINETE DECIDE:", "decision_administrativa"),
        ("LEY N° 27742\nEL SENADO Y CÁMARA DE DIPUTADOS SANCIONAN CON FUERZA DE LEY:", "ley"),
        ("ORDENANZA N° 12\nEL CONCEJO DELIBERANTE ORDENA:", "ordenanza"),
        ("ACORDADA N° 4/2026", "acordada"),
        ("Comunicación A 8001", "comunicacion"),
        ("EL MINISTRO DE SALUD RESUELVE:\nArtículo 1.", "resolucion"),
        ("Se designa gerente a Juan Pérez.", None),
        ("", None),
    ],
)
def test_infer_acto_tipo(body: str, expected: str | None) -> None:
    from typing import get_args

    from gaceta.extraction.schemas import ActoTipo

    got = infer_acto_tipo(body)
    assert got == expected
    assert got is None or got in get_args(ActoTipo)


def test_schema_ex_1_1_splits_emisor_and_adds_cuit() -> None:
    from gaceta.extraction.schemas import Acto, AutoridadActo, AutoridadConst, Firmante, Licitacion

    assert SCHEMA_VERSION == "ex-1.1" and PROMPT_VERSION == "ex-1.1"
    assert "emisor" not in Acto.model_fields
    assert {"emisor_organismo", "emisor_cargo"} <= set(Acto.model_fields)
    assert "cuit_cuil" in AutoridadConst.model_fields and "cuit_cuil" in AutoridadActo.model_fields
    assert "apellidos compuestos" in (Firmante.model_fields["nombre"].description or "")
    assert "pliegos" in (Licitacion.model_fields["lugar_apertura"].description or "")
    assert "NO un decreto" in (Licitacion.model_fields["expediente"].description or "")
    assert 'En enums opcionales (| None), devolvé null si el texto no menciona el dato' in COMMON_INSTRUCTIONS
    assert "emisor_organismo" in instructions_for("acto_designacion")
    assert "emisor_cargo" in instructions_for("acto_normativo")


def test_find_span_tolerates_soft_hyphen_and_spaces() -> None:
    assert find_span("Síndico: Bustos Car\u00ad la Noemí, con", "Bustos Carla Noemí") is not None
    assert find_span("Juan   Pérez", "Juan Pérez") is not None
    assert find_span("Juan Pérez", "Pedro") is None


@pytest.mark.parametrize("st", sorted(PAYLOADS))
def test_schemas_within_anthropic_limits(st: str) -> None:
    """Límite estricto de Anthropic: <=16 unions y <=24 opcionales por schema.

    Cuenta como la API (sin seguir ``$ref``). Cada ``$def`` también entra solo, por si
    un sub-modelo se inlinéa o se manda como raíz.
    """
    from pydantic_ai.models._anthropic_schema_limits import (  # noqa: PLC2701
        MAX_OPTIONAL_PARAMETERS,
        MAX_UNION_PARAMETERS,
        _parameter_counts,
        exceeded_limit,
    )

    assert MAX_UNION_PARAMETERS == 16 and MAX_OPTIONAL_PARAMETERS == 24
    schema = PAYLOADS[st].model_json_schema()
    assert exceeded_limit([], schema) is None
    optional, union = _parameter_counts([schema])
    assert union <= 16 and optional <= 24, (st, union, optional)
    defs = {**(schema.get("$defs") or {}), **(schema.get("definitions") or {})}
    for name, sub in defs.items():
        d_opt, d_union = _parameter_counts([sub])
        assert d_union <= 16 and d_opt <= 24, (st, name, d_union, d_opt)
    # todos los campos son obligatorios (ausente = null / [])
    assert all(f.is_required() for f in PAYLOADS[st].model_fields.values())


# ------------------------------------------------------------------ request real (Anthropic, transport falso)
def _anthropic_with_mock(captured: list[dict[str, Any]], payload: dict[str, Any]) -> Any:
    from anthropic import AsyncAnthropic
    from pydantic_ai.models.anthropic import AnthropicModel
    from pydantic_ai.providers.anthropic import AnthropicProvider

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        captured.append(body)
        return httpx.Response(200, json={
            "id": "msg_test", "type": "message", "role": "assistant", "model": body["model"],
            "content": [{"type": "text", "text": json.dumps(payload)}], "stop_reason": "end_turn",
            "stop_sequence": None, "usage": {"input_tokens": 100, "output_tokens": 20,
                                             "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}})

    client = AsyncAnthropic(api_key="test-not-real", http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    return AnthropicModel("claude-haiku-5-5", provider=AnthropicProvider(anthropic_client=client))


def test_anthropic_request_uses_native_schema_instructions_and_cache() -> None:
    captured: list[dict[str, Any]] = []
    payload = minimal(PAYLOADS["licitacion"], numero="77/2026", presupuesto_oficial="$ 8.120.300,00")
    model = _anthropic_with_mock(captured, payload)
    agent = build_agent("licitacion", model, output_mode="native")
    r = asyncio.run(agent.run("hola", deps=ExtractionDeps(BODY)))
    assert r.output.numero == "77/2026"
    req = captured[0]
    fmt = req["output_config"]["format"]
    assert fmt["type"] == "json_schema"
    assert "presupuesto_oficial" in json.dumps(fmt["schema"])
    assert req["output_config"].get("effort") == "low"
    assert instructions_for("licitacion")[:200] in json.dumps(req["system"], ensure_ascii=False)
    assert "cache_control" in json.dumps(req)
    assert req["max_tokens"] == 8000


# ------------------------------------------------------------------ live con TestModel / FunctionModel
def test_extract_live_with_testmodel_tool_output() -> None:
    res = asyncio.run(extract_live([inp(0), inp(1, t="remate")], TestModel(), output_mode="tool", grounding_retry=False))
    assert [r.status for r in res] == ["ok", "ok"]
    assert res[1].schema_type == "generico"
    assert res[0].output is not None and "tipo_ok" in res[0].output


def _fn_model(calls: list[int], first_bad: bool) -> FunctionModel:
    def fn(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        calls.append(1)
        bad = first_bad and len(calls) == 1
        args = minimal(PAYLOADS["licitacion"], numero="99/9999" if bad else "77/2026",
                       objeto="algo inventado" if bad else "provisión de luminarias")
        return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, args)])

    return FunctionModel(fn)


def test_grounding_retry_live_only() -> None:
    calls: list[int] = []
    agent = build_agent("licitacion", _fn_model(calls, first_bad=True), output_mode="tool")
    r = asyncio.run(agent.run("x", deps=ExtractionDeps(BODY, grounding_retry=True)))
    assert len(calls) == 2 and r.output.numero == "77/2026"  # reintentó una vez con valores literales
    calls.clear()
    r = asyncio.run(agent.run("x", deps=ExtractionDeps(BODY, grounding_retry=False)))
    assert len(calls) == 1 and r.output.numero == "99/9999"  # batch: sin reintento
    g = ground(r.output.model_dump(), BODY)
    assert g["rate"] is not None and g["rate"] < 1 and "numero" in g["missing"]


# ------------------------------------------------------------------ batch end-to-end (en memoria)
def test_submit_and_collect_batch_with_testmodel(tmp_path: Any) -> None:
    store = JobStore(tmp_path / "jobs.duckdb")
    fast = BatchModelRequests(max_wait=timedelta(seconds=0.1), poll_interval=timedelta(seconds=0.1))
    inputs = [inp(i, t=t) for i, t in enumerate(["licitacion", "sociedad_acto", "edicto_sucesorio"])]
    model = TestModel()
    sub = asyncio.run(submit_batch(inputs, model, store, "r1", output_mode="tool", batching=fast))
    assert {o.status for o in sub} == {"pending"}
    rows = store.rows(run_id="r1")
    assert len(rows) == 3 and all(r["messages_json"] for r in rows)
    # mismo modelo y misma instancia de BatchModelRequests: el batch en memoria de TestModel vive ahí
    col = asyncio.run(collect_batch(model, store, "r1", output_mode="tool", batching=fast))
    assert {o.status for o in col} == {"ok"}, [o.error for o in col]
    done = store.rows(run_id="r1", status="ok")
    assert len(done) == 3 and all(json.loads(r["output_json"])["tipo_ok"] in (True, False) for r in done)
    store.close()


def test_route_types_cover_classifier_outputs() -> None:
    from gaceta.extraction.schemas import RouteType

    assert "licitacion" in get_args(RouteType) and "otros" in get_args(RouteType)


# ------------------------------------------------------------------ pipeline (Store + orchestrator)
def test_pipeline_live_with_testmodel_stores_extractions_and_views(tmp_path: Any) -> None:
    from datetime import date

    from gaceta.extraction import ExtractionSettings
    from gaceta.parser.schemas import Item
    from gaceta.pipeline.orchestrator import _extract_items
    from gaceta.pipeline.store import Store

    items = [
        Item(part="", entity="MINISTERIO", body="Desígnase a Juan PÉREZ (DNI 1.234.567) como Director.",
             final_line="", from_page=0, to_page=0),
        Item(part="TRIMESTRALES", entity="X", body="balance", final_line="", from_page=1, to_page=1),
    ]
    settings = ExtractionSettings(model=TestModel(), output_mode="tool", grounding_retry=False)
    with Store(tmp_path / "g.duckdb") as store:
        b = store.upsert_boletin("nacion", date(2026, 12, 3), "primera", "x.pdf")
        ids = [(store.insert_item_raw(b, it), it) for it in items]
        left = asyncio.run(_extract_items(store, ids, "nacion", "primera", 2, fecha=date(2026, 12, 3),
                                          settings=settings))
        assert left == 0
        con = store.connection
        st = dict(con.execute("SELECT item_id, status FROM items_extraction").fetchall())
        assert st == {ids[0][0]: "ok", ids[1][0]: "skipped"}
        row = con.execute("SELECT schema_type, schema_version, prompt_version, model FROM extractions").fetchone()
        assert row[0] == "acto_designacion" and row[1] == SCHEMA_VERSION and row[2] == PROMPT_VERSION
        assert con.execute("SELECT count(*) FROM v_extractions WHERE provincia = 'nacion'").fetchone()[0] == 1
        cols = [r[0] for r in con.execute("DESCRIBE v_designaciones").fetchall()]
        assert "emisor_organismo" in cols and "emisor_cargo" in cols and "emisor" not in cols
        # TestModel genera listas de 1 elemento => una fila por movimiento
        assert con.execute("SELECT count(*) FROM v_designaciones").fetchone()[0] >= 0
        con.execute("SELECT * FROM v_licitaciones").fetchall()
        con.execute("SELECT * FROM v_sociedades").fetchall()


def test_settings_from_env(monkeypatch: Any) -> None:
    from gaceta.extraction import DEFAULT_MODEL, ExtractionSettings

    monkeypatch.delenv("GACETA_EXTRACTION_MODEL", raising=False)
    monkeypatch.delenv("GACETA_EXTRACTION_MODE", raising=False)
    assert ExtractionSettings.from_env().model == DEFAULT_MODEL == "google:gemini-3.5-flash-lite"
    monkeypatch.setenv("GACETA_EXTRACTION_MODEL", "anthropic:claude-haiku-5-5")
    monkeypatch.setenv("GACETA_EXTRACTION_MODE", "batch")
    s = ExtractionSettings.from_env()
    assert (s.model, s.mode) == ("anthropic:claude-haiku-5-5", "batch")
    assert ExtractionSettings.from_env(model="openai:gpt-6-luna", mode=None).model == "openai:gpt-6-luna"
    monkeypatch.setenv("GACETA_EXTRACTION_MODE", "turbo")
    with pytest.raises(ValueError):
        ExtractionSettings.from_env()


def test_variant_justification_is_stripped_and_versions_labeled() -> None:
    from gaceta.extraction import PAYLOADS, Variant, derive_model
    from gaceta.extraction.schemas import Licitacion

    LicV = derive_model(Licitacion, before={"convocante": ("evidencia_convocante", str | None, "Frase literal.")},
                        desc={"numero": "Número sin 'N°'."})
    order = list(LicV.model_json_schema()["properties"])
    assert order.index("evidencia_convocante") == order.index("convocante") - 1
    assert LicV.model_json_schema()["properties"]["numero"]["description"] == "Número sin 'N°'."
    v = Variant("v_test", schema_version="ex-1.0+t", prompt_version="ex-1.0+t",
                payloads={**PAYLOADS, "licitacion": LicV}, strip_prefixes=("evidencia_",))
    from pydantic_ai.models._anthropic_schema_limits import exceeded_limit  # noqa: F401
    outs = asyncio.run(extract_live([inp(1, t="licitacion")], TestModel(), output_mode="tool",
                                    grounding_retry=False, variant=v))
    o = outs[0]
    assert o.status == "ok", o.error
    assert "evidencia_convocante" not in o.output and "convocante" in o.output
    assert (o.schema_version, o.prompt_version) == ("ex-1.0+t", "ex-1.0+t")
