# Esquema de extracción (borrador v0.1)

Estado: **propuesta, sin cablear**. No cambia código ni tablas. Borrador pydantic
ejecutable en `.agent-tasks/schema-research/extraction_schema_draft.py`
(genera JSON Schema: envelope completo ≈30 KB; cada sub-esquema ≈9–11 KB).
Cómo elegir el método de cada campo: ver `docs/extraction-approaches.md`.

Mediciones sobre `boletin_grafo.duckdb` (rebuild del 2026-12-08, solo lectura):
24.925 `items_raw` de 174 boletines (Nación, CABA y Córdoba: 9 ediciones
2026-11-24..12-04; GBA: 18 ediciones 2026-11-06..12-04), 52,3 M caracteres de
`body`. Scripts reproducibles: `.agent-tasks/schema-research/coverage.py` (regex
por provincia/sección) y `classify.py` (clasificador por reglas + cobertura por
tipo). Salidas: `coverage.out` y `classify.out`.

Objetivo (MEMORY.md, brain `projects/gaceta/PROFILE.md`): el grafo
persona ↔ empresa ↔ cargo ↔ organismo ↔ licitación. Todo lo que no alimenta una
arista de ese grafo se extrae liviano o se deja en `otros`.

## 1. Hallazgos que condicionan el diseño

1. **Rutear por tipo de ítem, no por sección.** `store_extraction_results` rutea
   por `seccion` (primera → designación, segunda → sociedad, tercera →
   licitación). En GBA, la sección *primera* trae `LICITACIONES` (1.250),
   `SOCIEDADES` (1.040) y `CONVOCATORIAS` (458), y la *segunda* trae casi solo
   edictos judiciales. Con el ruteo actual, el extractor de designaciones
   recibiría unos 1.465 llamados a licitación y unas 936 sociedades de GBA.
2. **Un ítem tiene N hechos.** Un decreto designa a varias personas, una
   adjudicación tiene varios adjudicatarios y una constitución tiene varios socios.
   `DesignacionExtraida` hoy admite una sola persona. Por eso los sub-esquemas usan
   listas (`movimientos[]`, `adjudicaciones[]`, `socios[]`, `autoridades[]`).
3. **Gran parte es estructura y regex.** El `part` de Nación segunda ya trae el
   tipo societario (SRL/SA/SAS) y el de Nación tercera, el rubro. El `entity` de
   Nación primera es el organismo emisor y el de GBA "EDICTOS SUCESORIOS" es el
   causante. Los CUIT que encuentra la regex pasan el dígito verificador en el
   **99,0 %** de los casos (10.036 de 10.142), así que la regex más el checksum
   alcanza como fuente de identificadores.
4. **Los actos son largos.** `acto_normativo` y `acto_designacion` promedian unos
   5.850 caracteres, contra 330 de un sucesorio. Ahí se concentra el costo de LLM:
   unos 25 M de los 52 M de caracteres.
5. **Distinguir roles.** En sociedades aparecen escribanos y "autorizados"
   (abogados y contadores con matrícula) que **no** son socios. Si se mezclan, se
   crean aristas persona↔empresa falsas. Van en `profesionales[]`.

## 2. Tipos de ítem (clasificador por reglas, v0)

Orden de reglas: `part` → (`provincia`, `seccion`) → regex sobre los primeros 600
caracteres → regex de verbo de designación en el cuerpo. Código en `classify.py`.
Conteos sobre los 24.925 ítems:

| item_type | ítems | prom. chars | de dónde viene (top) | valor para el grafo |
|---|---:|---:|---|---|
| edicto_sucesorio | 6.117 | 331 | gba/segunda 5.635, cba/judiciales 468 | bajo (persona fallecida; sirve para dedup y alertas) |
| edicto_judicial | 3.718 | 1.745 | cba/judiciales 1.828, gba/segunda 1.599 | bajo-medio (ejecuciones fiscales: demandado) |
| acto_normativo | 3.478 | 5.863 | caba/decretos 1.794, gba/primera 880, nacion/primera 603 | medio (firmantes, adjudicaciones dentro de actos) |
| licitacion | 2.755 | 1.470 | gba/primera 1.465, nacion/tercera 713, caba/licitaciones 487 | **alto** |
| sociedad_acto | 2.414 | 1.215 | nacion/segunda 1.452, gba/primera 708 | **alto** (directorios, cesiones) |
| convocatoria_asamblea | 2.100 | 1.279 | cba/sociedades 830, gba/primera 639, nacion/segunda 619 | medio (firmante presidente ↔ entidad) |
| edicto_concursal | 1.312 | 1.822 | gba/segunda 868, nacion/segunda 230 | medio-alto (empresa en quiebra, síndico) |
| sociedad_constitucion | 862 | 3.393 | nacion/segunda 432, gba/primera 228, cba/sociedades 202 | **alto** |
| acto_designacion | 849 | 5.846 | caba/decretos 404, gba/primera 283, nacion/primera 125 | **alto** |
| notificacion_administrativa | 778 | 3.111 | cba/licitaciones (NOTIFICACIONES) 429, caba/notificaciones 349 | bajo-medio |
| concurso_cargo | 236 | 2.050 | caba/comunicados | bajo (cruza luego con designaciones) |
| otros:partido_politico | 105 | 941 | cba 56, nacion 49 | medio a futuro (autoridades partidarias) |
| remate | 90 | 3.710 | gba/segunda 60 | bajo |
| otros:comunicado / otros:convocatoria | 40 | — | caba/comunicados, nacion | — |
| skip | 34 | 560 | gba nómina de diarios, junta electoral, balances; caba/trimestrales | ninguno |
| matricula_profesional | 21 | 831 | gba/primera COLEGIACIONES | bajo |
| transferencia_fondo_comercio | 16 | 3.927 | nacion/segunda, gba | medio (vendedor ↔ comprador) |

Ese clasificador está **sin validar**. Es la primera tarea del gold set (≥100
ítems por tipo, ver `extraction-approaches.md`). Dudas conocidas:
- `acto_designacion` se decide con la regex de verbos (designa/limítase/acéptase
  la renuncia/asígnase funciones…). Detecta CONSIDERANDOs que *mencionan*
  designaciones sin hacerlas, así que hay que mirar el RESUELVE/DECRETA. Es el
  candidato natural para un clasificador "System One" o para un LLM local con una
  sola pregunta.
- Dentro de `acto_normativo` hay adjudicaciones y aprobaciones de contratación
  (en caba/decretos la regex "adjudic" aparece en el 21 %). No es un tipo aparte:
  es la lista `adjudicaciones[]` del acto.
- En Córdoba, la sección "licitaciones" es casi toda NOTIFICACIONES (Rentas,
  Unidad Ejecutora Ley 9150): solo 83 de 596 ítems son licitaciones reales.
- Nación primera trae 179 ítems de "DIRECCIÓN NACIONAL DE RELACIONES Y
  REGULACIONES DE[L TRABAJO]" (homologaciones de CCT) y 61 del BCRA. Quedan en
  `acto_normativo` con extracción mínima; se puede marcar `tema=cct` por `entity`.

**Skip** (no se extrae, se guarda `estado=skip`): CABA trimestrales, la nómina de
diarios inscriptos, junta electoral y balances. **Otros** (solo envelope y
menciones por regex/NER): partidos políticos, comunicados varios. No existe hoy
una categoría `otros` (brain `PROFILE.md`); esta propuesta la agrega.

## 3. Envelope común (`ItemExtraction`)

Un registro por ítem, haya o no payload.

| campo | origen | método |
|---|---|---|
| item_id, boletin_id, provincia, fecha_boletin, seccion, part, entity | `items_raw` + `boletines` | estructura (nunca el modelo) |
| item_type, item_type_metodo, item_type_confianza | clasificador | reglas → System One / LLM local si hay duda |
| payload | sub-esquema del tipo (discriminado por `item_type`) | ver §5 |
| identificadores[] | todos los CUIT/CUIL/DNI/LE/LC/matrícula del cuerpo, con `digitos` y `checksum_ok` | regex + checksum |
| montos[] | `$ 593.190.000,00`, montos en letras, USD | regex (+ LLM para el `concepto`) |
| fechas[] | numéricas y "19 de noviembre de 2026" | regex + parser |
| expedientes[] | GDE `EX-2026-56029086- -APN-DGDYD#JGM`, `Expte. N°…`, `E.E. N° 52.228.437/GCABA/…` | regex |
| actos_citados[] | "Decreto N° 2098/08", ids GDE `RESOL-2026-74-APN-SCYM` | regex |
| menciones[] | personas y organizaciones con rol | NER (GLiNER) → LLM para el rol |
| schema_version, extractor, estado, motivo_fallo, revisado_por_humano | pipeline | — |

Todo valor extraído es `Valor{texto, evidencia:[inicio,fin), metodo, confianza}`.
El `texto` es una copia literal (la regla actual de los prompts) y la forma
normalizada (`iso`, `valor`, `digitos`, `*_key`) la calcula **código
determinístico**. La `evidencia` en offsets permite QA tipo Drex (respuesta con
cita; brain `topics/parsers-pdf-y-ocr.md`, ítem
`items/2026/2026-11-23-drex-extraccion-con-citas.md`) y sirve directo como span
para entrenar GLiNER o spaCy.

## 4. Nodos, claves de normalización y dedup

| nodo | clave fuerte | clave débil (fallback) | notas |
|---|---|---|---|
| Persona | `dni:<7-8 dígitos>`. De un CUIT/CUIL 20/23/24/27 se toman los 8 dígitos del medio | `nom:<APELLIDO, NOMBRES sin tildes/títulos>@<provincia>` | La débil nunca une sola: une solo con co-ocurrencia (mismo organismo o empresa). Apellidos en MAYÚSCULAS ayudan a separar apellido y nombre (Nación segunda: "Melany Daniela CAMPAGNOLA"). |
| Organización-empresa | `cuit:<11 dígitos>` (prefijo 30/33/34) | `rs:<razón social norm>` | Norm: mayúsculas, sin tildes ni puntuación, tipo societario normalizado al final (S.A. → SA, S.R.L. → SRL, "SOCIEDAD ANÓNIMA UNIPERSONAL" → SAU). |
| Organización-organismo | `org:<jurisdicción>:<nombre norm>` (+ sigla GDE: APN-SCYM, GCABA-DGPMYCH) | — | El sufijo GDE del acto o expediente identifica la repartición. Conviene una tabla de alias. |
| Organización-juzgado | `juz:<jurisdicción>:<fuero>:<nro>:<secretaría>` | nombre norm | — |
| Cargo | `cargo:<org_key>:<cargo norm>[:<nivel>]` | — | Arista Persona -ocupa→ Cargo con desde/hasta y acto fuente. |
| Acto | `gde:<id>` (Nación y CABA, en ~50 % de los actos) | `<jurisdicción>:<tipo>:<número>/<año>:<emisor>` | Dedup de actos citados contra actos publicados. |
| Procedimiento | `<jurisdicción>:<convocante>:<tipo>:<número>/<año>` o el número de plataforma (BAC `525-4010-CME26`) | expediente | Une llamado → prórroga → preadjudicación → adjudicación. |
| Expediente | forma canónica GDE `EX-AAAA-NNNNNNNN--ORG` | dígitos + año | Pegamento entre actos, licitaciones y notificaciones. |

Validaciones determinísticas: checksum de CUIT/CUIL (mod 11), DNI entre 1.000.000
y 99.999.999, fecha del acto ≤ fecha del boletín, monto parseable y > 0, y
coherencia entre el prefijo del CUIT y el tipo (persona o empresa).

## 5. Sub-esquemas por tipo y método por campo

Leyenda de métodos: **E** = estructura (StyleProfile/part/entity), **R** = regex
(+ parser), **N** = NER entrenado (GLiNER/spaCy), **L** = LLM local con
decodificación restringida, **C** = LLM cloud. "Cob." es el % de ítems del tipo en
que la regex encontró *algo* (es un techo de recall, no una precisión), según
`classify.out`.

### 5.1 `acto_designacion` (849) y `acto_normativo` (3.478)

| campo | método | cob. regex | nota |
|---|---|---|---|
| acto.tipo / numero / año | R (cabecera) | 85–94 % | "Resolución 74/2026", "RESOLUCIÓN N.º 243/MJGC/26" |
| acto.gde_id | R | ~50 % | Nación y CABA |
| acto.emisor | E (`entity` en Nación) + R (sigla GDE) | — | CABA y GBA: de la cabecera |
| acto.fecha | R | 85–89 % | "Ciudad de Buenos Aires, 25/11/2026" |
| expedientes[] | R | 82–87 % | — |
| actos_citados[] | R | — | Del VISTO; bajo valor, sirve para dedup |
| firmantes[] (persona + cargo) | R (bloque final) → N | — | Hoy la firma suele quedar en `final_line` |
| movimientos[].persona.nombre | N → C para validar | — | — |
| movimientos[].persona.dni/cuil | R | 42 % | Ligar al nombre más cercano: L o C |
| movimientos[].tipo | L o C (o System One) | — | Enum de 9 valores |
| movimientos[].cargo / nivel_grado / unidad | C (gold) → L / fine-tune | 81 % con palabra de cargo | Es el campo más difícil |
| movimientos[].desde/hasta/plazo | R + L | — | "por 180 días hábiles" |
| adjudicaciones[] (en acto_normativo) | C → L | 21 % caba/decretos | Adjudicatario + CUIT + monto |
| tema | System One / L | — | Clasificación corta |

### 5.2 `licitacion` (2.755)

| campo | método | cob. regex | nota |
|---|---|---|---|
| evento | E (part Nación: ADJUDICACIONES / DICTÁMENES / PREADJUDICACIONES) + R (CABA: "Adjudicación -", "Preadjudicación -", "Rectificación -") | — | El resto, con L |
| convocante | E (`entity` Nación/CABA) + R | — | GBA: "MUNICIPALIDAD DE …" en `entity` |
| tipo_procedimiento + numero | R | 63 % | — |
| plataforma | R | — | COMPR.AR/BAC/PBAC por URL o formato de número |
| expediente | R | 66 % | — |
| objeto | R ("OBJETO:", "para el objeto:") → L | — | Texto libre |
| rubro | E (part Nación tercera) | 100 % Nación | — |
| presupuesto_oficial | R | 23 % (monto en general: 64 %) | — |
| valor_pliego | R | — | "Costo del Pliego: Sin costo" |
| fecha_apertura (fecha y hora) | R + L | 62 % | Las fechas relativas se resuelven con L |
| lugar_apertura | L | — | — |
| adjudicaciones[] (empresa/persona, CUIT, monto) | R para CUIT y monto; asociación con L o C | CUIT 5 % (sube en adjudicaciones) | Ej. "Cristian Silvestre Ayala (CUIT 23-92043965-9) … $22.470.000" |
| acto_autorizante | R | 17 % | "DI-2026-146-GCABA-DGPMYCH" |

### 5.3 `sociedad_constitucion` (862)

| campo | método | cob. regex | nota |
|---|---|---|---|
| sociedad.nombre | E (`entity` Nación, Córdoba) | ~100 % Nación | — |
| tipo_societario | E (part Nación) + R | — | — |
| cuit (de la sociedad) | R | 82 % hay algún CUIT | Suele ser de los socios; asignar con L |
| instrumento + fecha | R | 97 % fechas | "Por escritura publica del 24/11/2026" |
| socios[] (nombre, DNI, CUIT, nac., fecha nac., estado civil, profesión, domicilio) | N para nombres + R para ids; agrupar atributos por socio con L o C | DNI 93 % | Bloque muy regular en Nación: candidato ideal para fine-tune o GLiNER |
| aporte / participación | L o C | — | — |
| capital | R | 41 % "capital…$" (76 % algún $) | — |
| objeto | R (desde "Objeto:" hasta el próximo rótulo) | — | Clasificar rubro después (opcional) |
| plazo, cierre_ejercicio | R | — | — |
| domicilio_sede | R + L | — | — |
| autoridades[] (cargo + persona) | L o C | — | Presidente, gerente, director |
| profesionales[] (escribano, autorizado, matrícula) | R + L | escribano 5 %, matrícula 15 % | **No** son socios |

### 5.4 `sociedad_acto` (2.414)

| campo | método | cob. regex | nota |
|---|---|---|---|
| sociedad.nombre | E | — | — |
| sociedad.cuit | R | 69 % | Nación: "CUIT 30-70869678-8." al inicio |
| actos[] (enum multi-label) | System One / L | — | designación o renuncia de autoridades, cambio de sede, cesión… |
| fecha_acta, organo | R + L | 93 % fechas | — |
| autoridades[] (cargo, persona, alta/baja) | C (gold) → L / fine-tune | cargo kw 72 % | Ej. "PRESIDENTE: Sandra Paola CAMOIA" (patrón muy regular) |
| cesiones[] | L o C | — | — |
| nuevo_domicilio / capital / denominación | R + L | — | — |
| profesionales[] | R + L | 18 % matrícula | — |

### 5.5 `convocatoria_asamblea` (2.100)

| campo | método | nota |
|---|---|---|
| entidad (+ cuit) | E + R | 40 % CUIT |
| tipo, fecha_hora, lugar | R + L | — |
| orden_del_dia[] | R (numeración "1) …") | — |
| firmantes[] (presidente/secretario) | R + N | Única arista útil: persona ↔ entidad |

### 5.6 `edicto_concursal` (1.312)

| campo | método | cob. | nota |
|---|---|---|---|
| proceso | R | — | quiebra / concurso preventivo |
| deudor (persona o empresa, DNI/CUIT) | R (CUIT 60 %, DNI 64 %) + N | — | — |
| juzgado / secretaría | E (`entity` Nación) + R | 79 % | — |
| autos / expediente | R | 40 % | Carátula "X s/ quiebra" |
| síndico | R + L | — | — |
| fechas (presentación, verificación de créditos) | R + L | 61–71 % | — |

### 5.7 `edicto_sucesorio` (6.117): sin LLM

| campo | método | nota |
|---|---|---|
| causantes[] | E (`entity` GBA) + R ("herederos y acreedores de X") | Puede haber varios ("X y/o Y") |
| juzgado / departamento judicial | R | 93 % |
| dni | R | 19 % |
| fecha | R | — |

### 5.8 Resto (extracción liviana)

- `edicto_judicial`: subtipo (R: "DIRECCION DE RENTAS … C/ X" → ejecución
  fiscal), autos (R: "X c/ Y s/ Z"), actor, demandados (R + N), juzgado,
  expediente y monto (R).
- `notificacion_administrativa`: organismo (E), destinatarios (N + R: DNI 50 %,
  CUIT 34 %), motivo (System One / L), acto y expediente (R).
- `concurso_cargo`: organismo, cargos[], modalidad y fechas de inscripción (R + L).
  Después se cruza con designaciones.
- `remate`: martillero + matrícula (R 60 %), base (R 93 %), bien (L), juzgado,
  autos y deudor (R).
- `transferencia_fondo_comercio`: vendedor y comprador (R CUIT 100 % + L para el
  rol), comercio, domicilio, oposiciones.
- `matricula_profesional`: personas (R DNI 67 %), profesión, colegio.
- `otros`: `subtipo` + `resumen` opcional + menciones del envelope.

## 6. Mapeo a lo que existe

| hoy | propuesta |
|---|---|
| `PersonaExtraida` (un identificador) | `Persona` con `identificadores[]` + `persona_key` |
| `DesignacionExtraida` (una persona por ítem) | `ActoDesignacion.movimientos[]` |
| `SociedadExtraida` (socios sin rol ni profesionales; sin actos societarios) | `SociedadConstitucion` + `SociedadActo` |
| `LicitacionExtraida` (sin evento ni adjudicatarios) | `Licitacion` con `evento` + `adjudicaciones[]` |
| `ExtractionFailure(reason)` | `estado=fallo` + `motivo_fallo` en el envelope |
| ruteo por `seccion` en `store_extraction_results` | ruteo por `item_type` |
| tablas personas/designaciones/licitaciones/sociedades/sociedades_personas | Se mantienen como vistas o tablas materializadas del grafo. Sugerido: `items_extraction` guarda el JSON del envelope (ya existe, vacía) y se agregan tablas de nodos y aristas con `fuente_item_id`. **Sin cambios ahora.** |

## 7. Preguntas abiertas

1. ¿Entran al grafo los edictos sucesorios (6.117 en el snapshot de ~2 semanas, bajo valor) o
   alcanza con guardar el causante para dedup?
2. ¿Partidos políticos (autoridades partidarias) entra como PEP más adelante?
3. Datos personales (DNI, domicilio, estado civil) de particulares: definir qué se
   guarda y qué se publica. El brain advierte lo mismo para la "People API"
   (`items/2026/2026-11-26-jev-mas-grafos-de-conocimiento.md`).
4. Profundidad en `acto_normativo`: ¿solo firmantes y adjudicaciones, o también
   subsidios/beneficiarios?
