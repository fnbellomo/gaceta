"""Schemas de salida por tipo de ítem (pydantic), compartidos por pipeline y eval.

Convenciones (ver prompts.COMMON_INSTRUCTIONS):
- Todo campo `str` es una COPIA LITERAL del texto del ítem; los offsets los calcula
  `validators.ground()` (no se piden spans al modelo para ahorrar tokens de salida).
- Los únicos valores no literales son los `Literal[...]` (enums), los `bool` y, en
  `Generico`, `resumen` y `rol` (ver `NON_LITERAL_KEYS`).
- Todos los campos son obligatorios en el schema (sin defaults): ausente = null o [].
- Límites de Anthropic structured outputs (strict): <=16 parámetros con unions y <=24
  opcionales por request, contando solo los del nivel superior de cada schema (los
  sub-modelos van a `$defs` y no cuentan). Cada raíz tiene <=12 campos `X | None`.
  `tests/test_extraction_module.py` verifica el límite sobre el request real que arma
  pydantic-ai. Si un schema lo excediera, `build_agent(output_mode="tool")` usa Tool Output.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

SCHEMA_VERSION = "ex-1.1"

RouteType = Literal[
    "acto_designacion", "acto_normativo", "licitacion", "sociedad_constitucion", "sociedad_acto",
    "convocatoria_asamblea", "edicto_concursal", "edicto_sucesorio", "edicto_judicial",
    "notificacion_administrativa", "concurso_cargo", "remate", "transferencia_fondo_comercio",
    "matricula_profesional", "otros",
]


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid")


L = "Copia literal del texto."  # sufijo de descripción para campos literales


class Persona(_M):
    nombre: str | None = Field(description="Nombre y apellido tal como figura, sin cargo ni DNI. " + L)
    dni: str | None = Field(description="DNI tal como figura (p.ej. '41.765.271'). " + L)
    cuit_cuil: str | None = Field(description="CUIT/CUIL tal como figura (p.ej. '20-41765271-3'). " + L)


class Firmante(_M):
    nombre: str | None = Field(
        description="Nombre y apellido completos del firmante, sin recortar apellidos compuestos "
        "ni incluir títulos. " + L
    )
    cargo: str | None = Field(description="Cargo del firmante. " + L)


ActoTipo = Literal["ley", "decreto", "dnu", "decision_administrativa", "resolucion", "resolucion_conjunta",
                   "disposicion", "ordenanza", "comunicacion", "acordada", "otro"]


class Acto(_M):
    tipo: ActoTipo | None = Field(description="Tipo de acto.")
    numero: str | None = Field(description="Número del acto tal como figura (p.ej. '1234/2026'). " + L)
    fecha: str | None = Field(description="Fecha del acto tal como figura. " + L)
    gde_id: str | None = Field(description="Número GDE del propio acto (RESOL-..., DECTO-...); NO un expediente EX-. " + L)
    emisor_organismo: str | None = Field(
        description="Organismo que dicta el acto (p.ej. 'MINISTERIO DE SALUD', 'HOSPITAL ...', "
        "'PODER EJECUTIVO'), sin el cargo personal. " + L
    )
    emisor_cargo: str | None = Field(
        description="Cargo que dicta o firma el acto si figura en el encabezado/resolutivo "
        "(p.ej. 'EL MINISTRO DE SALUD', 'LA DIRECTORA', 'EL GOBERNADOR DE LA PROVINCIA'); "
        "null si solo figura el organismo. " + L
    )


class Adjudicacion(_M):
    adjudicatario: str | None = Field(description="Empresa o persona adjudicada. " + L)
    cuit: str | None = Field(description="CUIT del adjudicatario. " + L)
    monto: str | None = Field(description="Monto adjudicado con signo/moneda. " + L)


class Profesional(_M):
    nombre: str | None = Field(description="Nombre del profesional. " + L)
    rol: Literal["escribano", "autorizado", "abogado", "contador", "otro"] | None = Field(description="Rol.")
    matricula_o_registro: str | None = Field(description="Matrícula o registro profesional (nunca un DNI). " + L)


TipoMovimiento = Literal["designacion", "designacion_transitoria", "prorroga", "asignacion_funciones",
                         "limitacion_cese", "renuncia_aceptada", "reencasillamiento", "contratacion", "otro"]


class Movimiento(_M):
    persona: Persona
    tipo: TipoMovimiento | None = Field(description="Tipo de movimiento de personal.")
    cargo: str | None = Field(description="Cargo o función. " + L)
    nivel_grado: str | None = Field(description="Nivel/grado/función ejecutiva si figura. " + L)
    unidad: str | None = Field(description="Dirección/secretaría/organismo donde se ejerce. " + L)
    desde: str | None = Field(description="Fecha de inicio de vigencia. " + L)
    hasta: str | None = Field(description="Fecha de fin de vigencia. " + L)
    plazo: str | None = Field(description="Plazo (p.ej. '180 días hábiles'). " + L)


class _Root(_M):
    tipo_ok: bool = Field(description="true si el ítem corresponde al tipo indicado en los metadatos.")
    tipo_sugerido: RouteType | None = Field(description="Tipo correcto si tipo_ok es false; si no, null.")


class ActoDesignacion(_Root):
    acto: Acto
    firmantes: list[Firmante] = Field(description="Firmantes al pie.")
    movimientos: list[Movimiento] = Field(description="Un movimiento por persona del resolutivo (no de los considerandos).")
    expedientes: list[str] = Field(description="Números de expediente citados. " + L)


class ActoNormativo(_Root):
    acto: Acto
    firmantes: list[Firmante]
    tema: Literal["personal", "contrataciones", "regulacion", "subsidio_beneficio", "presupuesto",
                  "cct_laboral", "tarifas", "sumario_sancion", "otro"] | None = Field(description="Tema principal.")
    adjudicaciones: list[Adjudicacion] = Field(description="Solo si el acto adjudica o aprueba una contratación.")
    expedientes: list[str] = Field(description="Números de expediente citados. " + L)


class Licitacion(_Root):
    evento: Literal["llamado", "prorroga", "circular", "rectificacion", "preadjudicacion",
                    "dictamen_evaluacion", "adjudicacion", "desierta_fracasada", "otro"] | None
    convocante: str | None = Field(description="Organismo/municipio/empresa pública que contrata. " + L)
    tipo_procedimiento: Literal["licitacion_publica", "licitacion_privada", "contratacion_directa",
                                "contratacion_menor", "concurso_precios", "concurso_publico", "subasta",
                                "compulsa", "otro"] | None
    numero: str | None = Field(description="Número del procedimiento tal como figura (p.ej. '19/2026'). " + L)
    expediente: str | None = Field(
        description="Número de expediente administrativo (EX-..., Expte. ...); NO un decreto ni resolución. " + L
    )
    objeto: str | None = Field(description="Objeto de la contratación. " + L)
    presupuesto_oficial: str | None = Field(description="Monto con signo/moneda. " + L)
    valor_pliego: str | None = Field(description="Costo del pliego. " + L)
    fecha_apertura: str | None = Field(description="Fecha y hora de apertura de ofertas. " + L)
    lugar_apertura: str | None = Field(
        description="Lugar físico o portal donde se abren las ofertas (NO el lugar de retiro o compra de pliegos). " + L
    )
    adjudicaciones: list[Adjudicacion]


class Socio(_M):
    nombre: str | None = Field(description=L)
    dni: str | None = Field(description=L)
    cuit_cuil: str | None = Field(description=L)
    nacionalidad: str | None = Field(description=L)
    fecha_nacimiento: str | None = Field(description=L)
    estado_civil: str | None = Field(description=L)
    profesion: str | None = Field(description=L)
    domicilio: str | None = Field(description=L)
    aporte: str | None = Field(description="Cuotas/acciones o monto aportado. " + L)


class AutoridadConst(_M):
    nombre: str | None = Field(description=L)
    dni: str | None = Field(description=L)
    cuit_cuil: str | None = Field(description="CUIT/CUIL tal como figura. " + L)
    cargo: str | None = Field(description=L)


class SociedadConstitucion(_Root):
    razon_social: str | None = Field(description="Denominación con su tipo ('... S.A.'). " + L)
    tipo_societario: Literal["SA", "SRL", "SAS", "SAU", "SCA", "SCS", "cooperativa", "mutual",
                             "asociacion_civil", "fundacion", "otra"] | None
    cuit: str | None = Field(description="CUIT de la SOCIEDAD (no de los socios). " + L)
    instrumento: Literal["escritura_publica", "instrumento_privado", "otro"] | None
    fecha_instrumento: str | None = Field(description=L)
    domicilio_sede: str | None = Field(description=L)
    objeto_inicio: str | None = Field(description="Primeras 10-20 palabras del objeto. " + L)
    capital: str | None = Field(description="Monto del capital. " + L)
    plazo: str | None = Field(description=L)
    cierre_ejercicio: str | None = Field(description=L)
    socios: list[Socio]
    autoridades: list[AutoridadConst] = Field(description="Gerentes/directores/administradores designados (aunque sean socios).")
    profesionales: list[Profesional] = Field(description="Escribano interviniente y autorizados/abogados/contadores.")


class AutoridadActo(_M):
    nombre: str | None = Field(description=L)
    dni: str | None = Field(description=L)
    cuit_cuil: str | None = Field(description="CUIT/CUIL tal como figura. " + L)
    cargo: str | None = Field(description=L)
    alta: bool = Field(description="true si es designado; false si cesa o renuncia.")


class Cesion(_M):
    cedente: str | None = Field(description=L)
    cesionario: str | None = Field(description=L)
    cantidad: str | None = Field(description="Cantidad de cuotas/acciones. " + L)


class SociedadActo(_Root):
    razon_social: str | None = Field(description=L)
    cuit: str | None = Field(description=L)
    actos: list[Literal["designacion_autoridades", "renuncia_autoridades", "cambio_sede",
                        "aumento_reduccion_capital", "cesion_cuotas_acciones", "reforma_estatuto",
                        "cambio_denominacion", "disolucion_liquidacion", "fusion_escision", "otro"]]
    fecha_acta: str | None = Field(description=L)
    organo: Literal["asamblea_ordinaria", "asamblea_extraordinaria", "reunion_socios", "directorio", "otro"] | None
    autoridades: list[AutoridadActo]
    cesiones: list[Cesion]
    nuevo_domicilio: str | None = Field(description=L)
    nuevo_capital: str | None = Field(description="Capital resultante. " + L)
    nueva_denominacion: str | None = Field(description=L)
    profesionales: list[Profesional]


class ConvocatoriaAsamblea(_Root):
    entidad: str | None = Field(description="Entidad convocante. " + L)
    cuit: str | None = Field(description=L)
    tipo: Literal["ordinaria", "extraordinaria", "ordinaria_y_extraordinaria", "otra"] | None
    fecha_hora: str | None = Field(description="Fecha y hora (primera convocatoria). " + L)
    lugar: str | None = Field(description=L)
    firmantes: list[Firmante]


class Sindico(_M):
    nombre: str | None = Field(description="Nombre completo, sin título ('Cra.', 'Dr.'). " + L)
    domicilio: str | None = Field(description="Domicilio completo. " + L)


class EdictoConcursal(_Root):
    proceso: Literal["concurso_preventivo", "quiebra", "acuerdo_preventivo_extrajudicial", "otro"] | None
    deudor: Persona
    juzgado: str | None = Field(description="Juzgado con secretaría. " + L)
    autos: str | None = Field(description="Carátula. " + L)
    expediente: str | None = Field(description=L)
    sindico: Sindico
    fecha_presentacion_o_decreto: str | None = Field(description=L)
    verificacion_creditos_hasta: str | None = Field(description=L)


class Causante(_M):
    nombre: str | None = Field(description=L)
    dni: str | None = Field(description=L)


class EdictoSucesorio(_Root):
    causantes: list[Causante]
    juzgado: str | None = Field(description=L)
    departamento_judicial: str | None = Field(description=L)
    expediente: str | None = Field(description=L)


class EdictoJudicial(_Root):
    subtipo: Literal["ejecucion_fiscal", "citacion", "usucapion", "declaratoria", "penal", "otro"] | None
    autos: str | None = Field(description="Carátula 'X c/ Y s/ Z'. " + L)
    actor: str | None = Field(description=L)
    demandados: list[Persona]
    juzgado: str | None = Field(description=L)
    expediente: str | None = Field(description=L)
    monto: str | None = Field(description=L)


class NotificacionAdministrativa(_Root):
    organismo: str | None = Field(description="Organismo que notifica. " + L)
    destinatarios: list[Persona]
    motivo: Literal["intimacion", "notificacion", "citacion", "cesantia_exoneracion", "sumario",
                    "deuda_fiscal", "regularizacion_dominial", "otro"] | None
    acto_ref: str | None = Field(description="Acto que se notifica (p.ej. 'Resolución N° 123/2026'). " + L)
    expediente: str | None = Field(description=L)
    monto: str | None = Field(description=L)


class PersonaRol(_M):
    nombre: str | None = Field(description=L)
    dni: str | None = Field(description=L)
    cuit_cuil: str | None = Field(description=L)
    rol: str | None = Field(description="Rol breve (no literal): 'martillero', 'vendedor', 'postulante'...")


class OrganizacionRol(_M):
    nombre: str | None = Field(description=L)
    cuit: str | None = Field(description=L)
    rol: str | None = Field(description="Rol breve (no literal).")


class Generico(_Root):
    resumen: str | None = Field(description="Una frase breve (no literal) de qué es el aviso.")
    personas: list[PersonaRol]
    organizaciones: list[OrganizacionRol]
    montos: list[str] = Field(description=L)


PAYLOADS: dict[str, type[_Root]] = {
    "acto_designacion": ActoDesignacion,
    "acto_normativo": ActoNormativo,
    "licitacion": Licitacion,
    "sociedad_constitucion": SociedadConstitucion,
    "sociedad_acto": SociedadActo,
    "convocatoria_asamblea": ConvocatoriaAsamblea,
    "edicto_concursal": EdictoConcursal,
    "edicto_sucesorio": EdictoSucesorio,
    "edicto_judicial": EdictoJudicial,
    "notificacion_administrativa": NotificacionAdministrativa,
    "generico": Generico,
}

# campos NO literales (no se verifica que estén en el body)
NON_LITERAL_KEYS = frozenset({
    "tipo_ok", "tipo_sugerido", "tipo", "evento", "tipo_procedimiento", "tipo_societario", "instrumento",
    "actos", "organo", "proceso", "subtipo", "motivo", "tema", "alta", "rol", "resumen",
})
