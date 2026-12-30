# Enfoques de extracción: regex, NER, LLM local, cloud y fine-tuning

Estado: investigación y propuesta (2026-12-08). Acompaña a
`docs/extraction-schema.md`. No se hizo ninguna llamada a modelos pagos: todos los
números de costo son **estimaciones** con los supuestos explícitos de §6.

## 1. Qué dice el brain (`/workspace/brain`)

Se buscó (rg) en toda la wiki: structured output, extracción, NER, GLiNER,
spaCy, fine-tuning, LoRA, destilación, Ollama, MLX, NuExtract, outlines,
xgrammar, constrained, batch, caching, Anthropic, Claude, Llama, Meta y "system
one". **No hay nada** sobre spaCy, GLiNER, NuExtract, Ollama, MLX, decodificación
restringida, fine-tuning para extracción ni sobre Batch o caching de Anthropic.
Las decisiones de gaceta están vacías (`projects/gaceta/DECISIONS.md`: "Sin
decisiones registradas todavía"). Lo relevante:

- `projects/gaceta/PROFILE.md`: el objetivo es el grafo persona↔empresa↔cargo↔
  licitación. Hoy hay una llamada a Gemini 2.0-flash por ítem, no hay categoría
  `otros`, no se loguean tokens y los extractores están poco probados a escala.
- `topics/parsers-pdf-y-ocr.md`, ítem `items/2026/2026-11-23-drex-extraccion-con-citas.md`:
  Drex (Nace AI) responde con span y coordenadas y marca 84,1 en ExtractBench. Se
  sugiere para QA de campos LLM. → En el esquema, el `evidencia` de cada campo.
- `items/2026/2026-11-30-vercel-ai-gateway-modelos-de-extraccion.md`: modelos de
  extracción en el AI Gateway (ScaleDown Extract-1) con confianza por campo, en
  la nube.
- `topics/modelos-locales.md`, ítem `items/2026/2026-12-07-medextractor-liquid-extraccion-clinica.md`:
  MedExtractor (Liquid) es un encoder de 359M sobre LFM2.5 que extrae hasta 24
  campos definidos por el usuario, con spans exactos o null. Saca 63,8 F1 contra
  53,6 del mejor GLiNER y empata con Gemma 4 31B (64,0), a 0,3 s por nota en CPU.
  Está entrenado en inglés biomédico. Es la evidencia más fuerte del brain de que
  un modelo chico especializado alcanza a uno grande en extracción por campos.
- `topics/ontologias-grafos.md`, ítems `2026-11-26-jev-mas-grafos-de-conocimiento.md`
  y `2026-11-28-minicpm-ocr-y-jev-calificador.md`:
  - Usar **Jev** (preguntas Choice/Noul/Score) para poblar y puntuar aristas del
    grafo. Esto es el "System One", ver §3.4.
  - MiniCPM-OCR **Jev** (2B) es *otro* modelo con el mismo nombre: puntúa la
    calidad de una página extraída.
  - Hyper-Extract (`2026-11-30-hyper-extract-grafos-desde-documentos.md`): LLM →
    grafos y líneas de tiempo.
  - NVIDIA Auto Ontology es una capa de consulta, no un extractor.
- `items/2026/2026-11-25-gray-swan-red-teaming-fine-tuning.md`: habla de
  fine-tuning, pero de cómo deshace la seguridad de un modelo. No aplica.

Conclusión: el brain respalda el enfoque de **spans con evidencia** y el de
**modelo chico especializado**, más un **puntaje por arista**. Todo lo demás se
investigó en la web.

## 2. Cómo se reparte el trabajo (de lo medido)

De los 24.925 ítems (52,3 M caracteres), ver `extraction-schema.md` §2:
- ~6.150 (edictos sucesorios, skip) salen con estructura + regex, sin modelo.
- Identificadores, montos, fechas, expedientes, números de acto y procedimiento:
  regex + checksum (CUIT con dígito verificador válido en el 99,0 % de los
  matches).
- Lo que necesita modelo es **asociar y dar rol**: qué DNI es de qué persona,
  quién es socio, autoridad o profesional, qué cargo y en qué unidad, quién es el
  adjudicatario y por qué monto, y qué tipo de movimiento o acto societario es.
  Son unos ~7.000 ítems de alto valor (designación, constitución, acto
  societario, licitación, concursal) por snapshot.

## 3. Opciones (con fuentes, 2025–2026)

### 3.1 Destilar un NER (GLiNER/spaCy) con etiquetas de LLM
- **LANTNER** (2025): LLM (vía DSPy) anota y se hace fine-tune de un GLiNER
  compacto. Llega a F1 0,69 y supera a GLiNER zero-shot *y* al LLM directo. Satura
  cerca de **3.000 ejemplos**. https://doi.org/10.1109/coins65080.2025.11125737
- **CFM / Hugging Face**: Llama-3.1-70B etiqueta y Argilla revisa. Fine-tune de
  GLiNER de 87,0 a 93,4 F1 y de SpanMarker de 47 a 90,1, con hasta 80× menos costo
  que el LLM. https://aibriefing.imbch.dev/en/article/3270 (resume el caso).
- **Calidad de etiqueta**: con *silver* labels GLiNER da F1 59,0 y con *gold*,
  70,8. Hay que balancear pasajes con y sin entidad.
  https://amslaurea.unibo.it/id/eprint/33933/1/Master_thesis_Antonio_Lopez.pdf
- **spacy-llm + Prodigy**: `ner.llm.fetch` / `ner.llm.correct` → `data-to-spacy`
  → `spacy train`. Es "human-in-the-loop distillation".
  https://prodigy.ai/docs/large-language-models ·
  https://explosion.ai/blog/human-in-the-loop-distillation
  (Prodigy es pago; Argilla es la alternativa abierta.)
- **GLiNER2** (fastino): un solo esquema para entidades, clasificación, records y
  relaciones. Tiene checkpoint multilingüe `fastino/gliner2.5-multi-v1` (incluye
  español). https://github.com/fastino-ai/GLiNER2 ·
  https://huggingface.co/fastino/gliner2.5-multi-v1
- **Español legal**: RoBERTalex (PlanTL, RoBERTa base legal en español), para
  fine-tune de token classification. https://huggingface.co/PlanTL-GOB-ES/RoBERTalex
  No encontré un benchmark de GLiNER en texto legal en español.
- Para gaceta encaja con: nombres de persona, organización y cargo, y spans de
  domicilio y objeto. **No** resuelve bien las relaciones (qué DNI va con qué
  socio): para eso, LLM o reglas de proximidad.

### 3.2 LLM local con salida restringida (M3 Pro, 18 GB)
- **Ollama**: `format` acepta un JSON Schema (pydantic `model_json_schema()`) y
  restringe la salida. "Ollama's cloud currently does not support structured
  outputs". https://docs.ollama.com/capabilities/structured-outputs
- **MLX**: Outlines con `mlx-lm` (`outlines.from_mlxlm`) da JSON garantizado, con
  backends JSON Schema y XGrammar.
  https://dottxt-ai.github.io/outlines/latest/features/models/mlxlm/ ·
  https://dottxt-ai.github.io/outlines/latest/features/advanced/backends/
  Ojo: `mlx_lm.server` **ignora** `response_format` (issue abierto).
  https://github.com/ml-explore/mlx-lm/issues/1007
- **NuExtract 2.0** (NuMind, jul-2025): especializado en documento→JSON con una
  plantilla. Multilingüe y con ejemplos in-context. Versiones 2B (MIT, Qwen2-VL), 4B
  (licencia de investigación) y 8B (MIT), con 32k de contexto. La versión PRO
  (solo API) supera a GPT-4.1 por +9 F.
  https://numind.ai/blog/outclassing-frontier-llms-nuextract-2-0 ·
  https://huggingface.co/numind/NuExtract-2.0-2B
  Es el candidato local natural para sociedades y licitaciones.
- **En la Mac hoy**: no están instalados Ollama, LM Studio ni llama.cpp. Hay
  `mlx` 0.32 y `mlx_vlm` en el venv `.agent-tasks/docling-test`. **El disco tiene
  36 GB libres (92 % usado)**: alcanza para 2–3 modelos 4-bit de 2–8B, no para
  más.

### 3.3 Fine-tuning LoRA
- **Local con mlx-lm**: QLoRA automático si el modelo está cuantizado.
  https://github.com/ml-explore/mlx-lm/blob/main/mlx_lm/LORA.md
  Para una Mac de 18 GB: 7B 4-bit con batch 1, 8 capas y `--grad-checkpoint`,
  con un pico medido de ~11,1 GB en un piloto.
  https://lemon.dev.br/en/blog/lora-qlora-mlx-apple-silicon
  Entonces, un 3–4B entra con holgura y un 7–8B entra justo.
- **Meta (Llama)**: la guía oficial de fine-tuning es para open-weight
  (torchtune, peft, Axolotl, Unsloth; LoRA y QLoRA). Dice textual: "If you
  specifically need JSON formatted output, use structured output".
  https://dev.meta.ai/llama/docs/how-to-guides/fine-tuning
- **Claude**: no tiene fine-tuning en la API de Anthropic. Según la búsqueda, el
  único caso (Claude 3 Haiku en Bedrock) llegó a fin de vida el 2026-09-10.
  https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-anthropic-claude-3-haiku.html
  (verificar en la consola si importa). **Los créditos de Anthropic sirven para
  etiquetar y verificar, no para entrenar a Claude.**

### 3.4 Qué es "fine-tuning de los system one"
La interpretación más probable es la de los **System One / decision models**
(Jev de TypeSafe, Laya, Clef): en vez de generar texto, el modelo hace *una*
pasada y devuelve probabilidades sobre opciones tipadas (`choice`, `noul`,
`score`). Se los puede fine-tunear:
- Unsloth tiene "Train as → Decision model", con LoRA r16 y el formato
  `state` / `questions` / `gold`. Qwen3.5-0.8B pasa de 7 % a 74 % en BANKING77 y
  usa ~4 GB de VRAM. Fine-tunear Laya mismo pide 2,5 GB y 10 min. Se sirve con una
  API compatible con Jev.
  https://unsloth.ai/docs/basics/train-your-own-decision-model-with-unsloth ·
  https://unsloth.ai/docs/models/decision-laya
- Explicación conceptual y reproducción abierta (alpha-sys-1 sobre LFM2.5):
  https://marcodsn.me/blog/on-jev-and-system-one-models ·
  https://docs.tokios.com/concepts/system-one-models
- Variante académica: Koa-decision usa tokens atómicos de etiqueta y es
  competitiva con modelos de frontera en ruteo a ~0,5 s. https://arxiv.org/html/2609.36115
- Coincide con el brain: Jev con Choice/Noul/Score para poblar y puntuar aristas
  (`items/2026/2026-11-26-jev-mas-grafos-de-conocimiento.md`).

Para gaceta sirve en las decisiones cerradas: `item_type` cuando las reglas dudan,
"¿este acto *designa* o solo menciona?", `tipo_movimiento`, `actos[]` societarios,
"¿esta persona es socia, autoridad o profesional?" y el puntaje 0–1 de cada arista
antes de entrar al grafo. **No** sirve para extraer spans ni valores.

Interpretaciones alternativas, menos probables: (b) "System 1" como modelo rápido
en general, por oposición a un "System 2" que razona. (c) Que haya querido decir
"system prompts", es decir, optimizar prompts (DSPy, el mismo que usa LANTNER).
**A confirmar con Franco.**

Pendiente de verificar: si el entrenamiento de Unsloth corre en Apple Silicon o
necesita GPU NVIDIA (Colab o alquiler). La doc dice que la app "works on macOS",
pero los benchmarks son en GPU.

### 3.5 Cloud: Anthropic y Meta (docs oficiales)
**Anthropic**
- Structured outputs: `output_config.format = {type: "json_schema", schema}` hace
  decodificación restringida y está "Available: All models".
  https://platform.claude.com/docs/en/build-with-claude/structured-outputs
- Message Batches: **−50 %** en todo, hasta 100.000 requests por batch, casi
  siempre en menos de 1 h (máximo 24 h). Resultados disponibles 29 días. Acepta
  caching ("best-effort").
  https://platform.claude.com/docs/en/build-with-claude/batch-processing
- Prompt caching: escritura ×1,25 (TTL de 5 min) o ×2 (TTL de 1 h); lectura ×0,1,
  y ×0,05 en Opus 5.5 y Sonnet 5.5. Se acumula con el descuento de Batch. Precios
  base por MTok (entrada/salida): Opus 5.5 $4/$20, Sonnet 5.5 $2/$10, Haiku 5.5
  $0,10/$0,50 (prompts de hasta 100k).
  https://platform.claude.com/docs/en/build-with-claude/prompt-caching
- Sin fine-tuning (§3.3).

**Meta (Meta Model API, `api.meta.ai`)**
- La página de precios lista modelos **Muse** (Wonder, Spark, Ember), no Llama.
  Lo que hoy se llama "Llama API" parece ser esto: confirmar a qué aplican los
  créditos. https://dev.meta.ai/docs/pricing-rate-limits
- Structured output: `response_format` con `json_schema`, con decodificación
  restringida. Rechaza esquemas recursivos, permite hasta 10 niveles de anidamiento
  y es compatible con el SDK de OpenAI. https://dev.meta.ai/docs/structured-output
- Precios por MTok (entrada/salida):
  - Muse Ember 1.1: $0,07/$0,35. **Gratis hasta el 15-dic-2026 23:59 PT
    (16-dic 04:59 hora de Buenos Aires)**, con límite de 150 RPM y 3 M TPM.
  - Muse Spark 1.3: $1,25/$4,25. En "Contributor mode" baja a $0,10/$0,20 a
    cambio de que Meta **use prompts y respuestas para entrenar**. Los boletines
    son públicos, pero decide Franco.
  - Muse Wonder: $4/$20.
- No encontré fine-tuning alojado en la Model API. El fine-tuning documentado es
  de Llama open-weight, local o en GPU propia.

## 4. Plan recomendado

**F0 – capa determinística (sin costo, primero).** Implementar el clasificador
por reglas, regex + checksum + parsers de fecha y monto, `persona_key`/`org_key`
y el ruteo por `item_type`. Esto ya llena el envelope de todos los ítems y los
sucesorios completos.

**F1 – gold set con Claude (créditos de Anthropic).**
1. Muestra estratificada de ~1.500 ítems. Por tipo: 250 de acto_designacion y
   sociedad_constitucion; 200 de sociedad_acto y licitacion; 100 de concursal,
   acto_normativo, convocatoria, notificación y edicto_judicial; 30–50 del resto.
   Mezclar las 4 provincias y fechas distintas.
2. Claude Opus 5.5 vía **Batch + structured outputs**, con el sub-esquema del tipo
   (no el envelope de 30 KB) y la instrucción de devolver `evidencia` (offsets o
   cita literal verificable con `body.find`). System prompt y esquema cacheados
   (TTL de 1 h).
3. **Cross-check con Meta**: el mismo input con Muse (Ember 1.1 gratis si se
   corre antes del 15-dic; si no, Spark). Comparar por campo, con normalización
   determinística antes de comparar.
4. Lo que coincide queda *silver-plus*. Lo que discrepa (o tiene evidencia que no
   aparece en el texto) va a revisión humana: Argilla, o una página local simple
   sobre DuckDB. Esperable: 10–25 % de los ítems, a confirmar al medir.
5. Resultado: `gold.jsonl` versionado en `eval/`, que sirve de test de regresión y
   de set de entrenamiento.

**F2 – decidir el método por campo con el gold.** Medir precisión y recall por
campo de cada candidato:
- regex/estructura;
- GLiNER2 zero-shot;
- NuExtract-2.0-2B o 8B y un Qwen 3–4B 4-bit con Outlines (local);
- Haiku 5.5 en batch;
- System One para las decisiones cerradas.

Regla sugerida: para cada campo, el método más barato con F1 ≥ 0,95 en
identificadores y ≥ 0,90 en nombres y roles. Si ninguno llega, se fine-tunea (F3)
o se paga cloud.

**F3 – fine-tune donde rinda.**
- GLiNER2 con los spans del gold y silver (≈3.000 ejemplos según LANTNER).
- QLoRA con mlx-lm sobre un 3–4B (o NuExtract-2B) para socios, autoridades y
  movimientos, con 1–3k ejemplos.
- Un decision model (Unsloth) para item_type, tipo de movimiento, rol y puntaje de
  arista.

Todo local en la Mac (vigilar el disco) o en una GPU alquilada por horas, si
Franco lo aprueba.

**F4 – producción diaria.**
- Capa F0 sobre todo.
- NER y LLM local sobre ~1.000 ítems de alto valor por día (estimado: 2.500–2.800
  ítems por día en las 4 jurisdicciones).
- Haiku 5.5 en batch como fallback para lo que el modelo local no valide.
- Auditoría semanal del 1–2 % con Claude o Meta, usando el gold como test de
  regresión.

## 5. Qué confirmar con Franco

1. **"50 mensuales y 100"**: ¿cuál es de quién? Por ejemplo, ¿US$50/mes de
   Anthropic y US$100 de Meta, o al revés? ¿Son créditos de **API** (Console de
   Anthropic o Meta Model API) o de una suscripción (claude.ai, Muse Code)? Los de
   suscripción no sirven para Batch. ¿Vencen? ¿En qué workspace u org están?
2. ¿Autoriza llamadas a APIs externas para el gold (aunque sean gratis, como
   Ember)? ¿Acepta el Contributor mode de Meta?
3. ¿"System one" eran los decision models (Jev/Laya) o los system prompts?
4. ¿Se puede liberar disco (36 GB libres) o alquilar GPU para fine-tune?
5. Las preguntas abiertas del esquema (§7 de `extraction-schema.md`).

## 6. Estimaciones de costo (ESTIMACIONES, no medidas)

Supuestos:
- ~4 caracteres por token en español legal. Con ±20 %, el snapshot de 52,3 M
  caracteres da ≈ 11–16 M tokens; se usa 13,5 M.
- Prompt de sistema + sub-esquema ≈ 3.000 tokens, cacheado.
- Salida ≈ 700 tokens por ítem en el gold y ≈ 500 en producción.
- Los actos largos se recortan a ~12k caracteres para el gold.
- Precios de §3.5, con −50 % de Batch.
- Sin "thinking". Si se activa, sumar entre un 30 % y un 100 % a la salida.

| corrida | modelo | estimado |
|---|---|---|
| Gold 1.500 ítems (~1 M tokens de entrada propios + 4,5 M cacheados, ~1 M de salida) | Opus 5.5 batch | **≈ US$13** (rango 10–25) |
| — mismo | Sonnet 5.5 batch | ≈ US$7 |
| Cross-check 1.500 ítems | Muse Ember 1.1 | US$0 hasta el 15-dic; después ≈ US$0,5 |
| — mismo | Muse Spark 1.3 (standard) | ≈ US$6,5 |
| Snapshot completo de 24.925 ítems (~13,5 M de entrada, ~12,5 M de salida) | Haiku 5.5 batch | ≈ US$4 |
| — mismo | Sonnet 5.5 batch | ≈ US$80 |
| — mismo | Muse Ember 1.1 | ≈ US$5 |
| Producción diaria, solo los ~1.000 ítems de alto valor | Haiku 5.5 batch | ≈ US$0,2/día |

Con cualquiera de las dos bolsas de créditos alcanza para varios gold sets y
re-etiquetados. El costo real está en las horas de revisión humana de las
discrepancias, no en los tokens.

Local (sin medir en esta Mac). Throughput supuesto de un 3–4B 4-bit en M3 Pro:
~25–40 tok/s de generación. Con 500 tokens de salida da ~15–20 s por ítem, o sea
~5 h para 1.000 ítems por día. Sirve para el subset de alto valor, no para todo el
corpus. GLiNER corre en el orden de decenas a cientos de ms por ítem. **Hay que
medirlo antes de decidir.**
