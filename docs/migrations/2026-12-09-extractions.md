# 2026-12-09 — extracción única vía `gaceta.extraction`

Qué cambió:
- El pipeline extrae SIEMPRE con `gaceta.extraction`: `rules.classify` rutea cada ítem
  a uno de 11 esquemas (o `skip`, sin LLM) y un agente PydanticAI por tipo extrae.
  Se eliminó `gaceta/extractor/` (agentes por sección), `SectionConfig.extractor` /
  `store_seccion` y `Store.store_extraction_results` / `insert_*`.
- Nueva tabla `extractions` (una fila por ítem, `output_json` tipado por `schema_type`,
  con `schema_version`, `prompt_version`, `model`, grounding, usage y costo).
- `items_extraction.status`: `ok` | `failure` (pagado, no se reintenta) | `skipped`
  (reglas) | `submitted` (en un batch; `gaceta extract-collect` lo cierra).
  Los errores transitorios (red, 5xx, 429) no se marcan: la próxima corrida los reintenta.
- Nueva tabla `extraction_jobs` (historiales de mensajes de batches pendientes).
- Vistas: `v_extractions`, `v_designaciones` (una fila por movimiento), `v_licitaciones`,
  `v_sociedades`. Se recrean al abrir el Store.

Tablas viejas: `personas`, `designaciones`, `licitaciones`, `sociedades`,
`sociedades_personas` ya no se crean ni se escriben. En `boletin_grafo.duckdb`
están vacías; se pueden borrar a mano (no lo hace el código):

```sql
-- verificar que estén vacías primero
SELECT 'personas', count(*) FROM personas UNION ALL SELECT 'designaciones', count(*) FROM designaciones
UNION ALL SELECT 'licitaciones', count(*) FROM licitaciones UNION ALL SELECT 'sociedades', count(*) FROM sociedades
UNION ALL SELECT 'sociedades_personas', count(*) FROM sociedades_personas;
DROP TABLE sociedades_personas; DROP TABLE designaciones; DROP TABLE sociedades;
DROP TABLE licitaciones; DROP TABLE personas;
```

Configuración: `GACETA_EXTRACTION_MODEL` (default `google:gemini-3.5-flash-lite`),
`GACETA_EXTRACTION_MODE` (`live`|`batch`), `GACETA_EXTRACTION_MIN_INTERVAL`,
`GACETA_EXTRACTION_GROUNDING_RETRY`; o `--modelo` / `--modo-extraccion` en la CLI.
Vertex: `--modelo google-vertex:gemini-3.5-flash-lite`.

Cambio de cobertura: antes solo Nación (3 secciones), Córdoba (legislación,
sociedades, licitaciones) y GBA primera llamaban al LLM. Ahora toda sección
parseada pasa por `classify`; solo `skip` (TRIMESTRALES, BALANCES, JUNTA ELECTORAL,
NÓMINA*, GBA tercera = jurisprudencia) no paga LLM.
