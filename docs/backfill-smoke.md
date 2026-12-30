# Prueba de backfill: 2014, 2018 y 2022 (2026-12-21)

Una semana hábil por era (2014-09-15/19, 2018-09-17/21, 2022-09-19/23) en Nación, CABA, GBA y
Córdoba: descarga + split con los perfiles 2026, sin LLM. Scripts, DBs y PDFs en
`.agent-tasks/backfill-smoke/` (`run.sh`, `summary.py`, `volume.py`, `try_profiles.py`).

## Descarga: funciona en las 4
- Las fechas de 2014 se bajan con los scrapers actuales. No hay escaneados: todo tiene texto.
- Nación devuelve 429 con `Retry-After: 120` cada ~10-15 secciones seguidas; ~1 min por día en
  promedio, pero el 2022-09-22 seguía bloqueado después de 3 esperas
  (6 min), así que de Nación 2022 hay 3 días completos: hay que bajar Nación de a poco y con reanudación.
- GBA 2014/2018 publica además `sucesion` y `suplemento`; desde el 2026-12-22 se bajan.

## Split histórico (2026-12-22): perfil por fecha
El perfil se elige con la fecha de la edición (`SectionConfig.eras`). Los cambios de diseño, por bisección
sobre el sitio:

| | Hasta (exclusive) | Diseño |
|---|---|---|
| Nación | 2017-06-01 | 2 a 4 columnas |
| Nación | por cabecera, a más tardar 2025-04-08 | una columna; el perfil 2018 cubre 2017-06 a 2024 |
| GBA | 2018-11-26 | 2 y 3 columnas |
| Córdoba | 2016-01-05 | 3 columnas |
| CABA | — | el mismo desde 2014 |

**Corrección:** la primera versión de este informe decía que a Nación 2014 le alcanzaba con cambiar colores
(50 / 231 ítems). Era falso: el conteo parecía bien, pero el motor de layout mezclaba las columnas y cerca de la
mitad de los avisos salían con texto del vecino. Esos diseños se leen en el orden interno del PDF
(`parser/_stream.py`).

**Medido, 1 edición por semestre 2014-2025 más las semanas de prueba:**
- **Nación:** cada aviso va entre marcadores invisibles, así que hay conteo de verdad. 2014-2016: 5.904 de 5.905.
  2017-05-26 a 2025-04-08: exacto en los 40+ PDFs medidos.
- **GBA y Córdoba:** no hay marcadores; se midió qué parte del texto queda dentro de algún ítem (84-98 % en las
  secciones con edictos, sociedades y licitaciones) y se leyeron muestras.
- **GBA `sucesion` (2014-2018):** nueva; 282-706 causantes por edición que antes se descartaban. No va al LLM.
- **GBA `suplemento*`:** nuevas; decretos, licitaciones y sociedades.

**Arreglado el 2026-12-22** (varias fallas también estaban en la corrida diaria de 2026):
- Texto perdido: GBA transferencias, primer acto de Córdoba legislación, fondos de comercio de Córdoba, tablas de
  sucesorios de Nación segunda (fuera de los marcadores). Lo mide `pipeline/coverage.py` en cada corrida.
- Texto en otro aviso: Córdoba municipalidades (`StyleProfile.banded`).
- Nación, tramo 2024-04-09 a 2025-04-07: no se sabe qué día cambió el diseño; decide la cabecera del PDF
  (`Era.applies`). Falta probarlo con ediciones de esos meses: el sitio respondió 403 al bajarlas.

**Quedan flojas:** GBA judicial 2014-2018 sin causa identificable (`entity` es el comienzo del texto) y tres
ediciones de Córdoba municipalidades de 2016-2017 con 1 a 3 ítems de más.

**Ya no falla en silencio:** menos del 25 % del mínimo de ítems en un PDF de 20 páginas o más es ERROR.

## Volumen (miles de caracteres por día hábil, directo del PDF)
| | 2014 | 2018 | 2022 | 2026 |
|---|---|---|---|---|
| Nación | 1097 | 790 | 1095 | 1155 |
| CABA | 846 | 1237 | 1824 | 1629 |
| GBA (sin sucesion/suplemento) | 457 | 454 | 1219 | 1377 |
| Córdoba | 714 | 733 | 836 | 1196 |
| **Total** | **3114** | **3214** | **4974** | **5357** |

Promedio 2014-2026 interpolado: ~77 % de 2026. Con eso, 12 años × 4 jurisdicciones:
- LLM (Haiku batch, `backfill_cost.py` × 0,77): ~US$810 todo; **~US$435** con dedup, sucesorios por reglas y solo tipos del grafo.
- PDFs: ~43 MB/día → **~125 GB**.
- Es una semana por era: orden de magnitud, no presupuesto.

## Dedup (hecho)
`gaceta/extraction/dedup.py` + `_drop_republished` en el orchestrator. En la base 2026, 26,7 % de los ítems que
irían al LLM son republicaciones. Quedan `status='duplicate'` con `reason` = ítem original; `v_publicaciones` da
todas las fechas de cada aviso.
