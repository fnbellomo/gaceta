# Calibration status — StyleProfile por provincia/sección/época

Última actualización: 2026-12-22. Fuente de verdad de calibración.

## QA de scrapers (semana 2026-07-20 a 2026-07-27)

Bajamos la última semana de las 5 provincias contra los sitios reales y
validamos en detalle. Dos hallazgos, ambos corregidos:

- **Nación no seleccionaba fecha.** `GET /edicion/actualizar/{fecha}` mandaba
  `YYYY-MM-DD`; el JS propio del sitio (`calendario.js`, `onDayClick`) arma esa
  URL como `DD-MM-YYYY`. El formato ISO se ignoraba en silencio (200, body
  `{}`) y la sesión quedaba en la edición de "hoy". Verificado con md5: los 8
  días de la corrida de QA (y hasta fechas de 2025) devolvían el mismo PDF
  byte a byte. Cualquier backfill histórico corrido con el scraper viejo
  probablemente trajo copias repetidas del boletín del día de la corrida, no
  el boletín pedido. Fix: `gaceta/scrapers/nacion.py` ahora manda
  `fecha.strftime("%d-%m-%Y")`.
- **CABA con `page_range` congelado.** Los rangos estaban calibrados sobre la
  edición del 2026-05-20 (705 páginas); las ediciones reales de la semana
  variaron entre 497 y 812+ páginas, lo que rompía `page X not in document`
  en la mayoría de los días y corría el corte entre secciones (`decretos`
  devorando `comunicados`/`licitaciones`). Fix: `page_range` pasó a
  detectarse por contenido (`_detect_ranges` en `gaceta/sources/caba.py`) en
  vez de ser una constante — ver la sección CABA más abajo.
- **GBA: ventana de backfill corta** (resuelto 2026-12-08, ver abajo). El listado
  `ediciones-anteriores` sólo expone ~5 ediciones recientes; una fecha de 7
  días atrás ya había rolleado de la lista (vacío sin error). No es un bug —
  ya estaba documentado como límite de backfill — pero ahora sabemos el
  tamaño real de la ventana. Sin fix; pendiente si se necesita backfill GBA
  más profundo (paginación o endpoint distinto).
- **Neuquén y Córdoba:** sin hallazgos — el scraper de Neuquén encontró
  exactamente las 2 ediciones reales publicadas esa semana (confirmado contra
  el listado en vivo); Córdoba bajó y parseó bien todos los días hábiles.

## Verificación descarga → split (2026-11-24 a 2026-11-30)

Cinco días hábiles reales (24, 25, 26, 27 y 30; 28 y 29 fin de semana, sin
edición). SHA-256 distintos en los 58 PDF (ninguna edición repetida entre
fechas: el bug viejo de Nación no reapareció). `% body` corto y `% sin entity`
en 0 salvo ruido de 1% en Córdoba sociedades y 25% en un día de GBA
jurisprudencia (4 ítems).

| Provincia | Sección | Ítems observados | Nota |
|---|---|---|---|
| Nación | primera | 62–80 | por encima del ancla 36–60; 0% body corto, no es un merge |
| Nación | segunda | 262–390 | ancla 199–307 |
| Nación | tercera | 65–98 | 2026-11-27 daba 0 ítems / 47 págs: los H4 salen en teal `2301728` en vez de negro. Estilo alternativo en `TERCERA`; el fixture QA 2026-05-20 no tiene ese color. Re-split: 88 ítems |
| GBA | primera | 141–301 | 141 es una edición corta (86 págs), ancla 167–227 |
| GBA | segunda | 302–570 | ancla 443 (un solo día) |
| GBA | tercera | 4, o ausente | 24 y 25/11 no traen JURISPRUDENCIA en el listado |
| CABA | decretos | 197–308 | ancla 263 |
| CABA | comunicados | 29–35 | ancla 81 era una edición gorda |
| CABA | licitaciones | 52–66 | ancla 51 |
| CABA | notificaciones | 27–51 | ancla 68 |
| CABA | edictos | 0 págs o 1 ítem | "Edictos Particulares" no sale todos los días; colofón/hoja de firmas ya no cuentan |
| CABA | trimestrales | 1–2 ítems, o 0 págs | fix 2026-12-08: entity = título del organismo |
| Córdoba | legislacion | 3–29 | sigue 🟡 |
| Córdoba | judiciales | 232–312 | ancla 221 |
| Córdoba | sociedades | 130–165 | ancla 114 |
| Córdoba | licitaciones | 86–100 | ancla 46 |
| Córdoba | municipalidades | 1–15 | ancla 15 |

Hallazgos de descarga, corregidos en los scrapers:

- Nación: un `{}` en `/edicion/actualizar` no distingue éxito de fecha
  ignorada. El PDF se acepta solo si la fecha de tapa coincide con la
  pedida. Fin de semana = HTTP 500 (info, sin edición). 429/503 se reintenta.
- CABA: el fin de semana responde 302 a `noexiste.html`. El HEAD no sigue
  redirects.
- GBA: los PDF ya no son `<a download>`; son `<a href="/secciones/{id}/ver">`.
  Sin filtro el listado muestra 5 ediciones; desde 2026-12-08 el scraper pide
  `ediciones-anteriores?q[date_gteq]=F&q[date_lteq]=F` (el filtro del propio
  sitio) y llega a cualquier fecha. Desde 2026-12-22 también baja `sucesion` y `suplemento*`.
- Córdoba: el nombre de sección se lee del texto del enlace. Caminar todos
  los ancestros etiquetaba todo como municipalidades (el body nombra todas).

**`data/` reorganizado a `{prov}/{YYYY}/{MM}/`.** Pensando en backfill de ~20
años (× ~300 días × hasta 6 secciones), un directorio plano por provincia
queda inmanejable. `provincia_month_dir`/`dated_pdf_path` (`gaceta/scrapers/
base.py`) son el único lugar que construye esa ruta; ningún scraper asume que
el directorio ya existe. `data/` es ahora **gitignored** — cache operacional
del scraper, regenerable, no fuente de verdad. Las ~22 PDFs que tests/`eval/`
necesitan de forma permanente viven aparte en `tests/fixtures/{prov}/`
(plano, sin año/mes, versionado normalmente).

Smoke tests:

```bash
cd gaceta
uv run pytest tests/test_gba_regressions.py tests/test_cordoba_regressions.py \
  tests/test_caba_regressions.py tests/test_neuquen_regressions.py -q
```

Leyenda: ✅ ok · 🟡 limitaciones conocidas · ❌ no viable · \* constante histórica
sin cablear. 2014-2026 sí está cubierto: perfiles por fecha en `SectionConfig.eras`,
medidos en `docs/backfill-smoke.md`.

El `% sin final_line` **no es un indicador de bugs por sí solo**: en actos
normativos (Decretos/Leyes) es esperado — cierran con firma, no con timbre de
publicación pago.

## Control de texto perdido (2026-12-22)

`gaceta/pipeline/coverage.py`, en cada corrida. Todo tramo de 350 caracteres o más que
está en el PDF y en ningún ítem se informa con página y muestra. Lo que el perfil saca a
propósito (`span_filter`, márgenes) no cuenta; lo que no es un aviso (turnos de juzgados y
nómina de diarios en GBA judicial) se declara en `SectionThreshold`.

Al calibrar un perfil, este número tiene que dar 0 antes de mirar los conteos.

No detecta texto completo pero asignado al aviso equivocado (columnas mal leídas). Para eso,
comparar ítems con cierres impresos: Córdoba municipalidades da igual en 27 de 30 ediciones
2016-2026 (las otras tres, de 2016 y 2017, difieren en 1 a 3 ítems).

## Método (métrica engañosa)

**Antes de aceptar una mejora en "% sin `final_line`", inspeccionar manualmente
`body`/`entity`/`final_line` de una muestra**, no solo el agregado. Una mejora
sospechosa en el % con mínimo de `body` cercano a 0 es la alarma concreta (bug
real en GBA oficial: regex greedy que vaciaba el body).

Para calibrar un perfil nuevo: skill `.cursor/skills/calibrate-styleprofile/`.

## Nación (wired: PRIMERA / SEGUNDA / TERCERA)

| Sección | Épocas | Items | Estado |
|---|---|---|---|
| segunda | 2000\*, 2010\*, 2025, 2026 | 199–307 | ✅ |
| tercera | 2000\*, 2010\*, 2025, 2026 | 30–118 | ✅ |
| primera | 2000\*, 2010\*, 2026 | 36–60 | 🟡 % firma residual en 2000/2010 |

QA independiente 12/12: `eval/pdf2md_eval/results/fase_nacion_qa.md`.
Constantes `*_2000` / `*_2010` en `sources/nacion.py` sin cablear.

## GBA (PRIMERA=oficial, SEGUNDA=judicial, TERCERA=jurisprudencia)

| Sección | Épocas | Items | Estado |
|---|---|---|---|
| judicial / segunda | 2026 | 443 | ✅ |
| jurisprudencia / tercera | 2026 | 2 | ✅ |
| oficial / primera | 2010\*, 2025\*, 2026 | 167–227 | ✅ 2026 · 🟡 2010/2025 |

## Córdoba (nombres vigentes)

| Sección | Épocas | Items | Estado |
|---|---|---|---|
| sociedades | 2026 (+ tercera 2010\*/2025\*) | 114 | ✅ |
| judiciales | 2026 | 221 | ✅ |
| licitaciones | 2026 (+ cuarta 2010\*/2025\*) | 46 | ✅ |
| municipalidades | 2026 | 15 | ✅ |
| legislación | 2026 (+ primera 2025\*) | 10 | 🟡 |
| primera 2010 | — | — | ❌ no viable (anexo técnico) |

Mapeo histórico ↔ vigente: `"tercera"`→sociedades, `"cuarta"`→licitaciones,
`"primera"`→legislacion. PDFs viejos en `data/cordoba/{YYYY}/{MM}/*-seccion-{primera,tercera,cuarta}.pdf`.

## CABA (6 secciones lógicas + `page_range` dinámico)

Page count varía fuerte día a día (497–812+ páginas observadas en una sola
semana), así que `page_range` ya **no** es una constante: cada
`SectionConfig` lleva un `page_range_detector` (`_detect_ranges` en
`gaceta/sources/caba.py`) que ubica el arranque de cada sección por
contenido en el PDF concreto, no por número de página fijo. Método: saltear
la tabla de contenidos (sus líneas terminan en guiones de puntos —
`"....... 27"` —, el contenido real no) y buscar dónde reaparece el título
de cada sección ("Comunicados y Avisos", "Licitaciones", "Edictos
Oficiales" [= `notificaciones` en este código], "Edictos Particulares" [=
`edictos`], "Trimestrales") después de esa tabla. `decretos` no tiene título
propio: arranca donde termina la tabla de contenidos y corre hasta el
próximo marcador.

Valores de referencia (PDF 2026-05-20, detectados dinámicamente — ya no
hardcodeados):

| Sección | page_range detectado | Items | Estado |
|---|---|---|---|
| decretos | `range(29, 510)` | 263 | ✅ |
| trimestrales | `range(510, 511)` | 1 | ✅ |
| comunicados | `range(511, 602)` | 81 | ✅ |
| licitaciones | `range(602, 649)` | 51 | ✅ |
| notificaciones | `range(649, 701)` | 68 | ✅ |
| edictos | `range(701, 703)` | 5 | ✅ |

`licitaciones`/`notificaciones` cambiaron respecto a la calibración vieja
(602–654 / 654–701): el corte viejo estaba 5 páginas corrido — "Edictos
Oficiales" arranca en la 649, no en la 654 — así que esos conteos viejos
(54–92 / 65) medían el límite equivocado. Validado contra 5 ediciones reales
de la semana 2026-07-20/24 (497–812 páginas) sin errores ni secciones
vaciadas — `tests/test_caba_regressions.py::test_caba_detection_generalizes_across_live_week`.
`trimestrales` es opcional (no todas las ediciones traen informe trimestral;
0 páginas detectadas ⇒ 0 items, no error). Sin `extractor=` LLM todavía.

Cierre 2026-12-08:

- Las últimas páginas de cada edición (colofón "Jefe de Gobierno … LEY Nº
  2.739" y la "Hoja Adicional de Firmas" de GEDO) quedan fuera de todo rango
  (`_trailer_start`). Antes eran un ítem "Boletín Oficial" al final de edictos.
- `trimestrales`: el layout vigente abre cada aviso con títulos blancos
  Helvetica-Bold 16 ("Trimestral de contratos…"/"Rectificación" + organismo).
  El filtro genérico de CABA tira todo texto blanco y el `entity_pattern`
  viejo (`^Trimestral N`) no matcheaba nunca. Ahora el título del organismo es
  H4 y los rótulos se filtran: 1 ítem por aviso (fixture 05-20: 1; 07-22: 2;
  11-27: 2; 11-30: 1).
- PDF con dos ediciones (2026-11-24: BO-7500 de 6 págs + BO-7499): la
  detección arranca en la última tapa "Boletín Oficial - Publicación oficial"
  y loguea WARNING con las páginas salteadas. Antes la cola de la edición
  extra y la tapa+sumario de la principal caían dentro de decretos.

## Neuquén (`completo`)

| Sección | page_range | Items | Estado |
|---|---|---|---|
| completo | `range(1, 10)` | 20 | 🟡 2–3 casos organismo+título separados |

## Mecanismos (`gaceta/parser/`)

- `headers` — font/size/color; acepta lista de estilos alternativos por nivel
- `span_filter`, `default_section`, `final_line_pattern`
- `entity_pattern` / `footer_pattern`
- `entity_from_body_pattern` / `entity_exclude_pattern`
- `header_continuation_tolerance: dict[int, float]` — `0` desactiva un nivel
  (trade-off geométrico; no hay fix genérico para fusiones falsas H3/H4)
- `SectionConfig.page_range: range | None` — 0-idx, stop-exclusivo. O
  `SectionConfig.page_range_detector: Callable[[Path], range] | None` cuando
  el corte de página no es estable entre ediciones (CABA) — tiene prioridad
  sobre `page_range` si ambos están seteados.

## Deuda abierta

- Ground truth no-circular para **GBA judicial/segunda** (mismo método que
  `fase_nacion_qa.md`)
- Detección de era de formato / selección de StyleProfile por fecha
- GBA `primera` sigue con `extract_primera_async` (`DesignacionExtraida`).
  Normas que no son designaciones van a `ExtractionFailure` si se corre el
  LLM. `segunda` y `tercera` quedaron con `extractor=None` (no hay schema de
  edicto ni de jurisprudencia)
- Córdoba sociedades: un `final_line` a veces se come el resto del body por
  un corte con guión. No tocado (riesgo de regresión sin ground truth)
- CABA: la edición extra empaquetada al frente del PDF (ej. BO-7500 el
  2026-11-24) no se parsea; queda en WARNING. Si importa, partir el PDF por
  edición

Resuelto 2026-12-08: masthead de Córdoba como primer ítem
(`StyleProfile.table_exclude_pattern`), colofón de GBA pegado al último ítem
(`_gba_colophon_filter`), hoja de firmas CABA, CABA trimestrales en 0, y
backfill GBA (listado filtrado por fecha).
