"""Capa determinística: clasificador de tipo de ítem por reglas + helpers de regex/normalización.

Clasificador por reglas (mismas reglas que el experimento original). Sin dependencias de LLM.
El código del experimento no está incluido en este repo.
"""
from __future__ import annotations


import re
import unicodedata
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, get_args

from .schemas import ActoTipo

# ------------------------------------------------------------------ clasificador
def _R(p: str) -> re.Pattern[str]:
    return re.compile(p, re.I)


LIC = _R(r"licitaci[oó]n|contrataci[oó]n (directa|menor)|concurso de precios|compulsa|subasta inversa|adjudicaci[oó]n|preadjudicaci[oó]n|dictamen de evaluaci[oó]n|pliego|apertura de (sobres|ofertas)")
DESIG = _R(r"\b(des[ií]gn(a|ase|ese|anse)|lim[ií]tase|ac[eé]ptase la renuncia|dase por (designad|conclu)|pr[oó]rr[oó]gase .{0,40}designaci|as[ií]gnase .{0,30}funciones|enc[aá]rgase)")
ACTO = _R(r"^\s*(decreto|resoluci[oó]n|disposici[oó]n|decisi[oó]n administrativa|ley|ordenanza|comunicaci[oó]n|resol-|acordada)")
SUC = _R(
    r"sucesori|herederos\s*,?\s*(?:y\s+|e\s+)?(?:a\s+(?:los\s+)?)?acreedores|causante"
    r"|declaratoria\s+de\s+herederos|derecho\s+a\s+la\s+(?:herencia|sucesi[óo]n)"
)
QUI = _R(r"quiebra|concurso preventivo|s[ií]ndic")
CONV = _R(r"convoca|asamblea (general )?(ordinaria|extraordinaria)")
SOC_CONST = _R(r"constitu(y[oó]|ci[oó]n)|se constituy|instrumento (p[uú]blico|privado) de constituci|socios:")

ITEM_TYPES = [
    "acto_designacion", "acto_normativo", "licitacion", "sociedad_constitucion", "sociedad_acto",
    "convocatoria_asamblea", "edicto_concursal", "edicto_sucesorio", "edicto_judicial",
    "notificacion_administrativa", "concurso_cargo", "remate", "transferencia_fondo_comercio",
    "matricula_profesional", "otros", "skip",
]


def classify(prov: str, sec: str, part: str | None, ent: str | None, body: str | None) -> str:
    part = part or ""
    ent = ent or ""
    body = body or ""
    P = part.upper()
    head = body[:600]
    if P in ("TRIMESTRALES", "BALANCES", "JUNTA ELECTORAL") or P.startswith("NÓMINA"):
        return "skip"
    if prov == "gba" and sec == "tercera":  # jurisprudencia: sin esquema, no se paga LLM
        return "skip"
    if prov == "gba" and sec == "sucesion":  # una fila de tabla: el split ya da causante y juzgado
        return "skip"
    if P == "PARTIDOS POLÍTICOS":
        return "otros:partido_politico"
    if P in ("EDICTOS SUCESORIOS", "SUCESIONES") or (SUC.search(head) and sec in ("segunda", "judiciales", "notificaciones", "edictos")):
        return "edicto_sucesorio"
    if P.startswith("CITACIONES") or (sec in ("segunda", "judiciales") and QUI.search(head)):
        return "edicto_concursal" if QUI.search(head) else "edicto_judicial"
    if P in ("REMATES JUDICIALES", "REMATES COMERCIALES", "SUBASTAS ELECTRÓNICAS"):
        return "remate"
    if P in ("TRANSFERENCIAS DE FONDO DE COMERCIO", "TRANSFERENCIAS"):
        return "transferencia_fondo_comercio"
    if P == "COLEGIACIONES":
        return "matricula_profesional"
    if P.startswith("SOCIEDADES") or P in ("OTRAS SOCIEDADES", "SOCIEDADES COMERCIALES") or (prov == "cordoba" and sec == "sociedades"):
        if CONV.search(head):
            return "convocatoria_asamblea"
        return "sociedad_constitucion" if SOC_CONST.search(head) else "sociedad_acto"
    if P == "AVISOS COMERCIALES":
        # Constitución y convocatoria pueden caer en este part; no asumir sociedad_acto.
        if CONV.search(head):
            return "convocatoria_asamblea"
        return "sociedad_constitucion" if SOC_CONST.search(body[:1200]) else "sociedad_acto"
    if P == "CONVOCATORIAS":
        return "convocatoria_asamblea" if CONV.search(head) else ("licitacion" if LIC.search(head) else "otros:convocatoria")
    if (sec in ("tercera", "licitaciones") and prov in ("nacion", "caba")) or P == "LICITACIONES":
        return "licitacion"
    if prov == "cordoba" and sec == "licitaciones":
        return "licitacion" if LIC.search(head) else "notificacion_administrativa"
    if sec in ("judiciales", "edictos", "segunda"):
        return "edicto_judicial"
    if sec == "notificaciones":
        return "notificacion_administrativa"
    if prov == "caba" and sec == "comunicados":
        return "concurso_cargo" if re.search(r"concurso", ent + head, re.I) else "otros:comunicado"
    if LIC.search(head[:300]) and not ACTO.search(head):
        return "licitacion"
    return "acto_designacion" if DESIG.search(body) else "acto_normativo"


def base_type(t: str) -> str:
    """'otros:partido_politico' -> 'otros'."""
    return t.split(":", 1)[0]


# Valores que infer_acto_tipo puede devolver: subconjunto del enum Acto.tipo.
_INFERABLE_ACTO = frozenset({
    "decreto", "resolucion", "disposicion", "decision_administrativa",
    "ley", "ordenanza", "acordada", "comunicacion", "dnu",
})
_ACTO_TIPO_VALUES = frozenset(get_args(ActoTipo))

# Encabezado: lo más específico primero (DNU antes que decreto, decisión administrativa antes que el resto).
_HEADER_ACTO: tuple[tuple[re.Pattern[str], str], ...] = (
    (_R(r"decreto\s+de\s+necesidad\s+y\s+urgencia|\bD\.?\s*N\.?\s*U\.?\b"), "dnu"),
    (_R(r"decisi[oó]n\s+administrativa"), "decision_administrativa"),
    (_R(r"\bresoluci[oó]n\b|\bRESOL-\d"), "resolucion"),
    (_R(r"\bdisposici[oó]n\b"), "disposicion"),
    (_R(r"\bdecreto\b"), "decreto"),
    (_R(r"\bordenanza\b"), "ordenanza"),
    (_R(r"\bacordada\b"), "acordada"),
    (_R(r"\bcomunicaci[oó]n\b"), "comunicacion"),
    (_R(r"(?:^|\n)\s*ley\s+(?:n[°º.]?\s*)?\d"), "ley"),
)
# Fórmula dispositiva en cualquier parte del texto (el encabezado gana si ya clasificó).
_FORMULA_ACTO: tuple[tuple[re.Pattern[str], str], ...] = (
    (_R(r"\bdecreta\s*:|(?:^|\n)\s*decreta\s*(?:\n|$)"), "decreto"),
    (_R(r"\bresuelve\s*:|(?:^|\n)\s*resuelve\s*(?:\n|$)"), "resolucion"),
    (_R(r"\bdispone\s*:|(?:^|\n)\s*dispone\s*(?:\n|$)"), "disposicion"),
    (_R(r"\bdecide\s*:|(?:^|\n)\s*decide\s*(?:\n|$)"), "decision_administrativa"),
    (_R(r"\bordena\s*:|(?:^|\n)\s*ordena\s*(?:\n|$)"), "ordenanza"),
    (_R(r"sanciona(?:n)?\s+con\s+fuerza\s+de\s+ley"), "ley"),
)
_HEADER_END = _R(
    r"\bVISTO\b|\bCONSIDERANDO\b|\bDECRETA\s*:|\bRESUELVE\s*:|\bDISPONE\s*:|\bDECIDE\s*:|\bORDENA\s*:"
    r"|sanciona(?:n)?\s+con\s+fuerza\s+de\s+ley"
)
assert {t for _, t in (*_HEADER_ACTO, *_FORMULA_ACTO)} <= _INFERABLE_ACTO <= _ACTO_TIPO_VALUES


def _first_tipo(text: str, rules: tuple[tuple[re.Pattern[str], str], ...]) -> str | None:
    for rx, tipo in rules:
        if rx.search(text):
            return tipo
    return None


def _acto_encabezado(body: str) -> str:
    """Texto anterior al VISTO/CONSIDERANDO o a la fórmula dispositiva, tope 1000 caracteres."""
    m = _HEADER_END.search(body)
    end = m.start() if m else len(body)
    return body[: min(end, 1000)]


def infer_acto_tipo(body: str) -> str | None:
    """Tipo de acto por encabezado o fórmula dispositiva (DECRETA, RESUELVE, DISPONE, ...).

    None si el texto no alcanza. Solo devuelve valores del enum ``Acto.tipo``.
    """
    if not body or not body.strip():
        return None
    tipo = _first_tipo(_acto_encabezado(body), _HEADER_ACTO) or _first_tipo(body, _FORMULA_ACTO)
    if tipo is None or tipo not in _ACTO_TIPO_VALUES:
        return None
    return tipo


# ------------------------------------------------------------------ normalización
def strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def norm_text(s: str | None) -> str:
    if s is None:
        return ""
    s = strip_accents(s).upper()
    s = re.sub(r"[^\w$%/.\- ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip(" .")


def norm_ws(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def digits(s: str | None) -> str:
    return re.sub(r"\D", "", s or "")


_TITLES = re.compile(
    r"^(SR|SRA|DR|DRA|LIC|ING|ARQ|CPN|CONTADORA|CONTADOR|ABOGADA|ABOGADO|CRA|CR|ESC|PROF)\.?\s+",
    re.I,
)


def norm_persona(nombre: str | None) -> str:
    """Clave débil de persona: tokens en mayúsculas sin tildes ni títulos, ordenados."""
    n = norm_text(_TITLES.sub("", (nombre or "").strip()))
    toks = sorted(t for t in re.split(r"[\s,]+", n) if len(t) > 1)
    return " ".join(toks)


_SOC = [(r"SOCIEDAD ANONIMA UNIPERSONAL|S\.?A\.?U\.?$", "SAU"), (r"SOCIEDAD ANONIMA|S\.?\s?A\.?$", "SA"),
        (r"SOCIEDAD DE RESPONSABILIDAD LIMITADA|S\.?\s?R\.?\s?L\.?$", "SRL"),
        (r"SOCIEDAD POR ACCIONES SIMPLIFICADA|S\.?\s?A\.?\s?S\.?$", "SAS")]


_EXP_LEAD = re.compile(r"^(?:(?:EXPTE\.?|EXPEDIENTE|E\.E\.?|EE)\s+|(?:NRO\.?|N[°º])\s*)")


def norm_expediente(s: str | None) -> str:
    """Saca prefijos (Expte., Expediente, E.E., N°, Nro.), colapsa espacios y pasa a mayúsculas.

    None -> "".
    """
    if s is None:
        return ""
    t = norm_ws(strip_accents(s).upper())
    prev = None
    while t != prev:
        prev = t
        t = _EXP_LEAD.sub("", t, count=1).strip()
    return t


def norm_razon_social(rs: str | None) -> str:
    n = strip_accents(rs or "").upper().strip()
    for pat, rep in _SOC:
        n = re.sub(pat, rep, n)
    n = re.sub(r"[^\w ]+", " ", n)
    return re.sub(r"\s+", " ", n).strip()


# ------------------------------------------------------------------ identificadores
CUIT_RE = re.compile(r"\b(20|23|24|27|30|33|34)[-\s.]?(\d{8})[-\s.]?(\d)\b")
DNI_RE = re.compile(r"\b(?:D\.?\s?N\.?\s?I\.?|L\.?\s?E\.?|L\.?\s?C\.?|documento(?: nacional)? de identidad)\s*(?:N[°º.]*\s*)?:?\s*(\d{1,2}\.?\d{3}\.?\d{3})\b", re.I)
EXP_RE = re.compile(r"\b(EX-\d{4}-\d{6,9}-\s*-[A-Z0-9#\-]+|E\.?E\.?\s*N?[°º]?\s*[\d.]+/[\w/\-]+|Expte\.?\s*N?[°º.]*\s*[\w\-/.]+|Expediente\s*(?:N[°º.]*)?\s*[\w\-/.#]+)", re.I)
GDE_RE = re.compile(r"\b(RESOL|DECTO|DI|DISFC|RS|DCTO|IF|DNU|DECAD)-\d{4}-\d+-[A-Z0-9#\-]+")
MONTO_RE = re.compile(r"(?:\$|ARS|U\$S|USD|US\$)\s?\d{1,3}(?:\.\d{3})*(?:,\d{1,2})?|(?:\$|ARS)\s?\d+(?:,\d{1,2})?")
MESES = {m: i for i, m in enumerate(["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
                                      "septiembre", "octubre", "noviembre", "diciembre"], 1)}
MESES["setiembre"] = 9
FECHA_LARGA_RE = re.compile(r"\b(\d{1,2})\s+de\s+(" + "|".join(MESES) + r")\s+(?:de|del)\s+(\d{4})", re.I)
FECHA_NUM_RE = re.compile(r"\b(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{2,4})\b")


def cuit_ok(s: str) -> bool:
    d = digits(s)
    if len(d) != 11:
        return False
    w = [5, 4, 3, 2, 7, 6, 5, 4, 3, 2]
    t = sum(int(a) * b for a, b in zip(d[:10], w))
    r = 11 - t % 11
    r = 0 if r == 11 else (9 if r == 10 else r)
    return r == int(d[10])


def dni_from_cuit(s: str) -> str | None:
    d = digits(s)
    return d[2:10].lstrip("0") if len(d) == 11 and d[:2] in ("20", "23", "24", "27") else None


def persona_key(dni: str | None = None, cuit: str | None = None, nombre: str | None = None, prov: str = "") -> str | None:
    d = digits(dni).lstrip("0")
    if 6 <= len(d) <= 8:
        return f"dni:{d}"
    if cuit and cuit_ok(cuit):
        dd = dni_from_cuit(cuit)
        if dd:
            return f"dni:{dd}"
    n = norm_persona(nombre)
    return f"nom:{n}@{prov}" if n else None


def parse_monto(s: str | None) -> Decimal | None:
    if not s:
        return None
    m = re.search(r"\d[\d.]*(?:,\d{1,2})?", s)
    if not m:
        return None
    t = m.group(0)
    t = t.replace(".", "").replace(",", ".") if ("," in t or re.search(r"\.\d{3}(\.|$)", t)) else t
    try:
        return Decimal(t)
    except InvalidOperation:
        return None


def parse_fecha(s: str | None) -> date | None:
    if not s:
        return None
    m = FECHA_LARGA_RE.search(s)
    try:
        if m:
            return date(int(m.group(3)), MESES[m.group(2).lower()], int(m.group(1)))
        m = FECHA_NUM_RE.search(s)
        if m:
            y = int(m.group(3))
            y = y + 2000 if y < 100 else y
            return date(y, int(m.group(2)), int(m.group(1)))
    except ValueError:
        return None
    return None


def extract_f0(body: str) -> dict[str, Any]:
    """Pistas determinísticas por ítem (para comparar contra los modelos)."""
    body = body or ""
    cuits = []
    for m in CUIT_RE.finditer(body):
        s = "".join(m.groups())
        cuits.append({"cuit": s, "ok": cuit_ok(s), "span": [m.start(), m.end()]})
    dnis = [{"dni": digits(m.group(1)), "span": [m.start(1), m.end(1)]} for m in DNI_RE.finditer(body)]
    montos = [{"texto": m.group(0), "valor": str(parse_monto(m.group(0))), "span": [m.start(), m.end()]} for m in MONTO_RE.finditer(body)]
    fechas = []
    for rx in (FECHA_LARGA_RE, FECHA_NUM_RE):
        for m in rx.finditer(body):
            f = parse_fecha(m.group(0))
            if f:
                fechas.append({"texto": m.group(0), "iso": f.isoformat(), "span": [m.start(), m.end()]})
    exps = [{"texto": norm_ws(m.group(0)), "span": [m.start(), m.end()]} for m in EXP_RE.finditer(body)]
    gde = sorted({m.group(0) for m in GDE_RE.finditer(body)})
    return {"cuits": cuits, "dnis": dnis, "montos": montos[:50], "fechas": fechas[:50], "expedientes": exps[:30], "gde": gde[:30]}


_SOFT_HYPHEN = re.compile("\u00ad\\s*")


def find_span(body: str, quote: str | None) -> list[int] | None:
    """Offsets de una cita literal en el body (tolerante a espacios y guiones de corte). None si no aparece."""
    if not quote:
        return None
    i = body.find(quote)
    if i < 0 and "\u00ad" in body + quote:
        # el PDF parte palabras con guion blando ("Ele\u00ad na"); comparamos sin esos cortes
        b2, q2 = _SOFT_HYPHEN.sub("", body), _SOFT_HYPHEN.sub("", quote)
        if q2 and (j := b2.find(q2)) >= 0:
            return [j, j + len(q2)]  # offsets sobre el body sin cortes (aproximados)
        body, quote = b2, q2
    if i >= 0:
        return [i, i + len(quote)]
    pat = r"\s+".join(re.escape(t) for t in quote.split())
    if not pat:
        return None
    m = re.search(pat, body)
    if m:
        return [m.start(), m.end()]
    m = re.search(pat, body, re.I)
    return [m.start(), m.end()] if m else None


# ------------------------------------------------------------------ ruteo a schema
SCHEMA_TYPES = (
    "acto_designacion", "acto_normativo", "licitacion", "sociedad_constitucion", "sociedad_acto",
    "convocatoria_asamblea", "edicto_concursal", "edicto_sucesorio", "edicto_judicial",
    "notificacion_administrativa", "generico",
)


def schema_key(item_type: str) -> str:
    """Tipo de ruteo ('otros:comunicado', 'remate', ...) -> schema a usar ('generico' si no hay uno propio)."""
    return item_type if item_type in SCHEMA_TYPES else "generico"
