# Landmark-1 (Landbase) — piloto 2026-12-20

Código: `.agent-tasks/model-compare/landmark/` (client.py, specs.py, run_pilot.py, score5.py, diag.py, conf.py).
Salida: `.agent-tasks/model-compare/results/pilot-5-landmark/landmark.jsonl`. Referencia: Opus ex-1.0 (pilot-3).

## Hechos de la API (verificados)
- `POST https://api.landbase.com/inference/extractions`, Bearer. **Cloudflare bloquea el User-Agent de urllib (403, code 1010)**: mandar otro UA.
- Español OK. Devuelve valor literal + offsets + confianza por campo y por fila. `output_tokens` siempre 0.
- `cached_input_tokens` = 0: las instrucciones de campos se cobran en cada request. Promedio 1.313 tok de entrada/ítem.
- Latencia mediana 0,8 s (máx 1,9 s), 8 en paralelo sin 429.
- No hay enums/bool/clasificación ni structs anidados: el tipo de ítem y los campos categóricos quedan fuera.

## Resultados (95 ítems, 10 tipos, solo campos extractivos)
| | Landmark | Haiku (ex-1.0) |
|---|---|---|
| costo/ítem | US$0,000055 | ~0,00023 |
| acuerdo escalar vs Opus | 0,70 | 0,78 |
| list-F1 vs Opus | 0,76 | 0,80 |
Mejor que Haiku: acto_normativo, sociedad_constitucion. Peor: acto_designacion, edicto_judicial, licitacion.convocante/lugar_apertura.
Parte de la brecha es de definición (span literal vs paráfrasis, bordes del span, Landmark extrae donde Opus dejó vacío).
Confianza: >=0,97 -> 97-100% de acuerdo (24% de los campos); <0,9 -> 62%. Está razonablemente calibrada.
Ruteo por ítem inútil: 92% de los ítems tienen algún campo <0,9.
No medido: precisión real (sin gold humano), efecto del ruido de Opus como referencia.

## Adenda 2026-12-20 — gold parcial por adjudicación ciega
Scripts en `.agent-tasks/model-compare/landmark/` (mkcases, truth, ensemble, analysis, cmp_variants). Casos y veredictos en
`results/adjudicacion_{ciego,clave,veredictos}.json`. El árbitro es un agente-LLM ciego (NO humano); 25/127 casos marcados "dudosa".
Universo: 401 campos escalares de 93 ítems; los 274 campos donde los 4 modelos coinciden se asumen correctos (cota superior).

| modelo | acierto en 127 campos en disputa | acierto global estimado |
|---|---|---|
| Opus | 94% | 98,0% |
| Gemini Flash-Lite | 82% | 94,3% |
| Landmark | 80% | 93,8% |
| Haiku (low) | 77% | 92,8% |
| Haiku ex-1.1 high thinking | 84% (costo 2,3x: US$0,00051 vs 0,00022/ítem) | n/c (subestimado por bordes de span) |
| voto Haiku+Gemini+Landmark | — | 95,8% |

Perfil de error: Haiku/Gemini inventan (16-17 casos) y Landmark omite (13). Veto de Landmark (si dice null, anular) sobre Haiku: +14/-8 campos.
Landmark: determinístico; limpieza de texto y instrucciones ricas NO mejoran (-0,4/-1,4 pts, ruido). "Acuerdo con Opus" subestima a Landmark: sus diferencias son sobre todo de borde de span.
Límites: n chico (diferencias de ~12 campos no son significativas), solo escalares, listas sin evaluar.
