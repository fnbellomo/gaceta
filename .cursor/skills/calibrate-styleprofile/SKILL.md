---
name: calibrate-styleprofile
description: >-
  Calibrate a new StyleProfile for an Argentine Boletín Oficial province/section
  in gaceta. Use when adding or fixing PDF→Item parsing for a source, when the
  user asks to calibrate a StyleProfile, suggest_profile, inspect_styles,
  render_bbox, entity_pattern/footer_pattern, or when a province/section has no
  wired profile / wrong item counts.
---

# Calibrate a StyleProfile

Work from the `gaceta/` uv project root. Read `docs/calibration-status.md` first
for current coverage and known limits. Do **not** invent a cross-province section
taxonomy — each province keeps its own section names.

## Goal

Produce a wired `SectionConfig(style=StyleProfile(...), page_range=...)` in
`gaceta/sources/{provincia}.py` that, on a real anchor PDF under `data/{provincia}/`,
yields an item count in a documented range, with spot-checked `body`/`entity`/
`final_line` quality — then update `docs/calibration-status.md` and add a
regression smoke test.

## Workflow

### 1. Get an anchor PDF

Prefer an existing file in `data/{provincia}/`. Otherwise download:

```bash
uv run python -c "
import asyncio, httpx
from datetime import date
from pathlib import Path
from gaceta.scrapers.<prov> import <Prov>Scraper

async def main():
    async with httpx.AsyncClient(timeout=60) as client:
        print(await <Prov>Scraper().download_date(date(YYYY, M, D), Path('data'), client))
asyncio.run(main())
"
```

Note the on-disk `seccion` name(s). CABA emits 6 logical secciones that share one
physical PDF (URL dedup in `BaseScraper.download_date`).

### 2. Inspect typography

```python
from gaceta.parser import inspect_styles
from gaceta.parser.calibrate import suggest_profile

pdf = "data/<prov>/<date>-<seccion>.pdf"
print(inspect_styles(pdf).head(25).to_string())
print(suggest_profile(pdf).to_code("<NAME>"))
```

`suggest_profile` ranks header candidates only — it does **not** set
`entity_pattern`, `footer_pattern`, `final_line_pattern`, `default_section`,
`span_filter`, or `page_range`. Those come from reading the document.

### 3. Decide the opening/closing mechanism

Pick the **smallest** set that works (composable; see `StyleProfile` docstring):

| Situation | Mechanism |
|---|---|
| Clear H2/H3/H4 by font/size/color | `headers={2/3/4: HeaderStyle(...)}` — lists allowed per level |
| No usable H2 (tab/side label lost) | `default_section="..."` **required** if `headers={}` |
| Notices start with a stable regex, no H4 | `entity_pattern` |
| Openings vary, closing line is stable | `footer_pattern` (+ implicit next-item open) |
| Entity from pattern is a truncated placeholder | `entity_from_body_pattern` (capture groups) |
| H4 style also used for bold body labels | `entity_exclude_pattern` |
| Closing stamp/signature | `final_line_pattern` (always set key; `""` if no match). Omit the field entirely to keep Nación `"e. …"` fallback |
| Cover/index/masthead pages break parsing | `SectionConfig.page_range=range(start, stop)` (0-idx, stop-exclusive) |
| Multiline title false-merges | lower `header_continuation_tolerance[level]` (0 disables) |
| Watermark / running header noise | `span_filter` |

**CABA lesson:** `headers={}` + `default_section` is mandatory — without it,
`Item(part=...)` fails validation and you get zero items.

**final_line rule:** if `final_line_pattern` is set, `_flush` always passes an
explicit `final_line` (including `""`). Never rely on `% sin final_line` alone —
spot-check that bodies are non-empty (greedy patterns can swallow short notices;
core guardrail is 300 chars, tighten regexes further for FDO-style signatures).

### 4. Wire into `sources/{provincia}.py`

- One file per province; export `SECTIONS: dict[str, SectionConfig]`.
- Wire the **current-era** profile as `SectionConfig.style`. An older layout goes
  in `SectionConfig.eras` as `Era(until, profile)`, `until` being the first
  edition date with the next layout. Never edit the current profile to fit an
  old edition.
- 3-4 column editions (up to 2016-2018): use `reading_order="stream"`. The
  layout engine interleaves their columns, and item counts do not show it: read
  sample bodies.
- Do not rename sections to force a shared vocabulary across provinces.
- Optional: `extractor=` / `store_seccion=` only if an LLM extractor already fits.

### 5. Validate visually + by count

First check that no text is lost: `measure_coverage(pdf, items, profile).lost_runs`
(`gaceta/pipeline/coverage.py`) must be empty. A normal item count hides a whole
section without titles.

```python
from gaceta.parser import GacetaParser
from gaceta.sources.<prov> import <PROFILE>

pages = list(range(a, b))  # or None / list(section.page_range)
imgs = GacetaParser(<PROFILE>).render_bbox(pdf, pages=pages[:3])
imgs[0].save("debug.png")

items = GacetaParser(<PROFILE>).split(pdf, pages=pages)
print(len(items), sum(1 for i in items if not i.final_line))
# Spot-check 5–10 items: entity real? body non-empty? final_line correct?
```

Acceptance:
1. Item count in a plausible range for that edition (document it).
2. Manual sample of `body`/`entity`/`final_line` looks right.
3. No empty bodies from `final_line_pattern` greed.

### 6. Tests + status doc

- Add/extend `tests/test_<prov>_regressions.py` with a smoke count against the
  anchor PDF (and `page_range` dispatch if used).
- Update the table in `docs/calibration-status.md`.
- Run `uv run pytest tests/test_<prov>_regressions.py tests/test_split.py -q`.

## Anti-patterns

- Do not replace Nación's wired profiles without re-running
  `eval/pdf2md_eval/results/fase_nacion_qa.md` (must stay 12/12).
- Do not rename `PRIMERA`/`SEGUNDA`/`TERCERA`: they are the current-era profiles
  and tests import them. Older eras get their own constants.
- Do not treat `% sin final_line` as a quality score for normative acts.
- Do not hardcode CABA `page_range` as universal across dates without checking
  at least one other edition.
