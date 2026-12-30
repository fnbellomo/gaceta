"""Instrucciones estáticas (cacheables) para la extracción por tipo de ítem.

Portadas del prompt v1 del piloto, sin el bloque
"ESQUEMA JSON DE SALIDA": el schema ahora lo manda pydantic-ai como structured output.
El código del experimento no está incluido en este repo.
Nada dinámico (fechas, ids) acá: así el prefijo es idéntico para todos los ítems del tipo
y el proveedor lo puede cachear. Cualquier cambio de texto => subir PROMPT_VERSION.
"""

from __future__ import annotations

import json
from typing import Any

PROMPT_VERSION = "ex-1.1"

COMMON_INSTRUCTIONS = """\
Sos un extractor de datos de Boletines Oficiales argentinos (Nación, Provincia de Buenos Aires, \
Ciudad de Buenos Aires y Córdoba). Recibís UN ítem ya segmentado (metadatos + texto) y devolvés \
SOLO los datos del esquema de salida provisto. Texto en español legal argentino.

REGLAS (obligatorias):
1. COPIA LITERAL: todo campo de texto debe ser una subcadena EXACTA del texto del ítem (mismas \
mayúsculas, tildes, puntuación y números; podés recortar espacios en los bordes). No normalices,\
 no traduzcas, no completes, no resumas. Un programa verificará que cada valor aparezca textual \
en el ítem: los valores que no aparezcan cuentan como error.
2. Si un dato no figura, usá null (o lista vacía). Nunca inventes ni infieras datos ausentes.
3. Los únicos valores no literales son los enums y booleanos del esquema (y "rol"/"resumen" en \
el esquema genérico, que deben ser breves).
En enums opcionales (| None), devolvé null si el texto no menciona el dato, y "otro" solo cuando \
el texto nombra explícitamente una categoría fuera del listado.
4. Identificadores: en "dni" copiá solo el número tal como aparece (p.ej. "41.765.271"); en \
"cuit"/"cuit_cuil" copiá el CUIT/CUIL tal como aparece (p.ej. "30-70869678-8").
5. Montos: copiá la expresión con el número (p.ej. "$593.190.000,00"); si solo está en letras, \
copiá las letras.
6. Fechas: copiá la fecha como figura (p.ej. "24/11/2026" o "19 de noviembre de 2026").
7. Personas: una entrada por persona. Un nombre por campo "nombre", sin cargo ni DNI adentro.
8. Roles: escribanos, abogados, contadores y "autorizados" que firman o publican el aviso NO son\
 socios ni autoridades: van en "profesionales". Los firmantes de un acto van en "firmantes".
9. Clasificación: "tipo_ok"=true si el ítem corresponde al tipo indicado en los metadatos. Si \
no, "tipo_ok"=false, "tipo_sugerido"=el tipo correcto, y completá igual lo que aplique del \
esquema (lo demás en null). Si tipo_ok es true, "tipo_sugerido" va null.
10. Sé compacto: sin texto fuera del JSON.

TIPOS DE ÍTEM (para tipo_sugerido):
- acto_designacion: decreto/resolución/disposición cuyo resolutivo designa, cesa, acepta \
renuncias, prorroga designaciones o asigna funciones a personas.
- acto_normativo: cualquier otro acto administrativo o norma (incluye aprobaciones de \
contrataciones).
- licitacion: llamado, prórroga, circular, preadjudicación, dictamen o adjudicación de una \
contratación.
- sociedad_constitucion: constitución de una sociedad.
- sociedad_acto: otros actos societarios (autoridades, sede, capital, cesiones, reformas, \
disolución).
- convocatoria_asamblea: convocatoria a asamblea de sociedad/asociación/club/cooperativa.
- edicto_concursal: concurso preventivo o quiebra.
- edicto_sucesorio: cita a herederos y acreedores de un causante.
- edicto_judicial: otros edictos judiciales (ejecuciones fiscales, citaciones, usucapión, etc.).
- notificacion_administrativa: notificación/intimación/citación de un organismo a personas o \
empresas.
- concurso_cargo: llamado a concurso para cubrir cargos públicos.
- remate, transferencia_fondo_comercio, matricula_profesional, otros: lo que su nombre indica.
"""

TYPE_INSTRUCTIONS: dict[str, str] = {
    "acto_designacion": """\
TIPO: acto_designacion. Extraé el acto (tipo, número tal como figura, fecha, id GDE tipo \
"RESOL-2026-74-APN-SCYM" si está, emisor_organismo y emisor_cargo), firmantes (al pie) y UN \
movimiento por persona del \
resolutivo (ARTÍCULO 1°, 2°...), NO de los considerandos. tipo de movimiento: designacion \
(permanente), designacion_transitoria, prorroga (de una designación), asignacion_funciones, \
limitacion_cese (limítase, dase por concluida, cese), renuncia_aceptada, reencasillamiento, \
contratacion, otro. cargo = cargo o función textual; nivel_grado = nivel/grado/función ejecutiva\
 si figura (p.ej. "Nivel A - Grado 0"); unidad = dirección/secretaría/organismo donde se ejerce;\
 desde/hasta = fechas de vigencia si figuran; plazo = p.ej. "180 días hábiles". expedientes = \
números de expediente citados.""",
    "acto_normativo": """\
TIPO: acto_normativo. Extraé el acto (tipo, número, fecha, id GDE, emisor_organismo y \
emisor_cargo), firmantes, un "tema"\
 y, SOLO si el acto adjudica o aprueba una contratación, las adjudicaciones (adjudicatario, \
CUIT, monto). expedientes = números de expediente citados. Si en realidad designa/cesa personas,\
 marcá tipo_ok=false y tipo_sugerido="acto_designacion".""",
    "licitacion": """\
TIPO: licitacion. evento según el aviso (llamado, prorroga, circular, rectificacion, \
preadjudicacion, dictamen_evaluacion, adjudicacion, desierta_fracasada, otro). convocante = \
organismo/municipio/empresa pública que contrata. numero = número del procedimiento tal como \
figura (p.ej. "19/2026" o "525-4010-CME26"). objeto = descripción del objeto. \
presupuesto_oficial, valor_pliego (costo del pliego), fecha_apertura (fecha y hora de apertura \
de ofertas), lugar_apertura. adjudicaciones = empresas o personas adjudicadas/preadjudicadas con\
 CUIT y monto si figuran.""",
    "sociedad_constitucion": """\
TIPO: sociedad_constitucion. razon_social, tipo_societario, cuit de la SOCIEDAD (no de los \
socios; casi nunca figura al constituirse), instrumento y su fecha, domicilio_sede, \
objeto_inicio = las primeras 10-20 palabras del objeto copiadas textual, capital, plazo, \
cierre_ejercicio. socios = cada socio/accionista con sus datos tal como figuran y su aporte \
(cuotas/acciones o monto). autoridades = gerentes/directores/presidente/administradores \
designados (pueden ser también socios). profesionales = escribano interviniente y \
autorizados/abogados/contadores que publican.""",
    "sociedad_acto": """\
TIPO: sociedad_acto. razon_social y cuit de la sociedad; actos = lista de actos societarios del \
aviso; fecha_acta y organo (asamblea/reunión de socios/directorio). autoridades = cada persona \
designada (alta=true) o que cesa/renuncia (alta=false) con su cargo. cesiones = cedente, \
cesionario y cantidad de cuotas/acciones. nuevo_domicilio / nuevo_capital / nueva_denominacion \
si cambian. profesionales = autorizados/abogados/contadores/escribanos que publican.""",
    "convocatoria_asamblea": """\
TIPO: convocatoria_asamblea. entidad convocante y su cuit, tipo de asamblea, fecha_hora y lugar \
(primera convocatoria), firmantes (presidente, secretario, etc. con su cargo).""",
    "edicto_concursal": """\
TIPO: edicto_concursal. proceso (concurso_preventivo, quiebra, ...), deudor (persona o empresa \
con DNI/CUIT), juzgado (con secretaría), autos (carátula), expediente, síndico (nombre y \
domicilio), fecha de presentación o de la resolución que abre el proceso, fecha límite de \
verificación de créditos.""",
    "edicto_sucesorio": """\
TIPO: edicto_sucesorio. causantes (cada fallecido/a con DNI si figura), juzgado, departamento \
judicial, expediente.""",
    "edicto_judicial": """\
TIPO: edicto_judicial. subtipo, autos (carátula "X c/ Y s/ Z"), actor, demandados (personas o \
empresas con DNI/CUIT), juzgado, expediente, monto reclamado si figura.""",
    "notificacion_administrativa": """\
TIPO: notificacion_administrativa. organismo que notifica, destinatarios (personas o empresas \
con DNI/CUIT), motivo, acto_ref (acto que se notifica, p.ej. "Resolución N° 123/2026"), \
expediente, monto.""",
    "generico": """\
TIPO: genérico (concurso_cargo, remate, transferencia_fondo_comercio, matricula_profesional u \
otros). resumen = una frase breve (no literal) de qué es el aviso. personas y organizaciones \
mencionadas con su rol breve (no literal; p.ej. "martillero", "vendedor", "comprador", \
"postulante", "matriculado"), montos citados.""",
}


def instructions_for(schema_type: str) -> str:
    return COMMON_INSTRUCTIONS + "\n" + TYPE_INSTRUCTIONS[schema_type]


def format_prompt(item_type: str, body: str, meta: dict[str, Any] | None = None) -> str:
    """Mensaje de usuario: metadatos del ítem + texto. `item_type` es el tipo de ruteo."""
    m = {"tipo_indicado": item_type, **{k: v for k, v in (meta or {}).items() if v is not None}}
    return "METADATOS: " + json.dumps(m, ensure_ascii=False) + "\n\nTEXTO DEL ÍTEM:\n" + body
