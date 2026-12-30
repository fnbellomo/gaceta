"""gaceta.extraction — extracción estructurada por tipo de ítem (pydantic-ai), compartida por
pipeline (live) y eval (batch).

    from gaceta.extraction import classify, build_agent, extract_live, submit_batch, collect_batch

Ver docs en .agent-tasks/model-compare/DESIGN_extraction_refactor.md.
"""

from .agents import ExtractionDeps, OutputMode, build_agent, output_type_for
from .jobs import JobStore
from .prompts import COMMON_INSTRUCTIONS, PROMPT_VERSION, TYPE_INSTRUCTIONS, format_prompt, instructions_for
from .rules import SCHEMA_TYPES, classify, schema_key
from .run import ExtractionInput, ExtractionOutcome, collect_batch, default_batching, extract_live, submit_batch
from .schemas import NON_LITERAL_KEYS, PAYLOADS, SCHEMA_VERSION
from .settings import DEFAULT_MODEL, ExtractionMode, ExtractionSettings
from .validators import ground
from .variants import BASE, Variant, derive_model

__all__ = [
    "BASE", "Variant", "derive_model",
    "COMMON_INSTRUCTIONS", "DEFAULT_MODEL", "NON_LITERAL_KEYS", "PAYLOADS", "PROMPT_VERSION", "SCHEMA_TYPES", "SCHEMA_VERSION",
    "TYPE_INSTRUCTIONS", "ExtractionDeps", "ExtractionInput", "ExtractionMode", "ExtractionOutcome",
    "ExtractionSettings", "JobStore", "OutputMode",
    "build_agent", "classify", "collect_batch", "default_batching", "extract_live", "format_prompt", "ground",
    "instructions_for", "output_type_for", "schema_key", "submit_batch",
]
