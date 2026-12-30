# CLAUDE.md

Guidance for agents working in this repo. Architecture decisions and validated
status live in `MEMORY.md` — this file is navigation + commands only.

## Overview

`gaceta/` parses Argentine Boletín Oficial PDFs into structured data.

| Path | Role |
|---|---|
| `gaceta/` | Package: parser, sources, scrapers, pipeline, cli, extraction |
| `data/{prov}/{YYYY}/{MM}/` | Scraper output cache — **gitignored**, not source of truth. Regenerate with `gaceta.cli --solo-descarga`. |
| `tests/fixtures/` | Tiny public PDF sample. The full curated set used by the private test/eval suites is not in this repo. |
| `docs/` | `recipes.md`, `calibration-status.md` |
| `eval/` | QA harness (separate uv project) |
| `notebooks/` | `demo.ipynb`, `pipeline_smoke.ipynb` |
| `.cursor/skills/calibrate-styleprofile/` | How to author a new StyleProfile (`.claude/skills/` is a symlink for Claude Code) |

## Commands

`gaceta/` and `eval/` are separate uv projects — run from the matching directory.

```bash
uv sync
uv run pytest tests/
uv run ruff check gaceta tests
uv run mypy gaceta
uv run python -m gaceta.cli --help
```

## Architecture (split-pipe)

Public API: `GacetaParser` (`gaceta/parser/parser.py`).

1. `StyleProfile` (`parser/profile.py`) — header styles + optional
   entity/footer/final_line patterns, `default_section`, `span_filter`, etc.
2. `iter_pages()` (`parser/_extract.py`) — PyMuPDF spans + tables as markdown
3. `_layout.py` / `_merge.py` — columns and span merges
4. `ItemSplitter` (`parser/_split.py`) — state machine → `list[Item]`
5. `sources/{provincia}.py` — one file per province; `SECTIONS` maps seccion →
   `SectionConfig(style, eras?, page_range?)`. All five provinces are
   calibrated for the current era (see `docs/calibration-status.md`).

**Calibrate a new / broken profile:** read and follow
`.cursor/skills/calibrate-styleprofile/SKILL.md`. Helpers:
`inspect_styles(pdf)`, `suggest_profile(pdf)`, `GacetaParser.render_bbox(pdf)`.

**Pipeline:** `gaceta.cli` → `gaceta.pipeline.orchestrator.run_pipeline`
(download → parse with `page_range` → optional LLM extract → DuckDB).

## Tooling

From each project's `pyproject.toml`: ruff line length 100 / Python 3.14;
mypy strict + `ignore_missing_imports`; pytest `testpaths = ["tests"]`.
