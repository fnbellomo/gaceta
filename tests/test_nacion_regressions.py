"""Regression test for the confirmed entity-name-contamination defect found in the
independent Nación QA (gaceta/eval/pdf2md_eval/results/fase_nacion_qa.md) - a real
PDF already in the repo, not synthetic spans.

Note: `fase_nacion_qa.md`'s original write-up also flagged
"PROCEDIMIENTOS ADMINISTRATIVOS" (nacion-qa-primera-continuacion-1) as a second,
similar defect - re-investigated while implementing this fix and found to be a
misdiagnosis, not a bug: across primera pages 3-9, "PROCEDIMIENTOS ADMINISTRATIVOS"
is the genuine, correctly-styled H4 category label the Boletín itself reuses for
several distinct decrees that don't get their own named heading (same pattern as
"SECRETARÍA DE CULTURA" for Decreto 368 - the decree number is always body text,
never a header, for both). No fix applied for that case; see the corrected note in
results/fase_nacion_qa.md.
"""

from pathlib import Path

from .conftest import require_fixture
from gaceta.parser import GacetaParser
from gaceta.sources.nacion import SEGUNDA

FIXTURES = Path(__file__).parent / "fixtures" / "nacion"


def test_nuevos_label_does_not_merge_into_entity_name() -> None:
    """nacion-qa-segunda-random-4: the "NUEVOS" subsection boilerplate label used
    to merge into the next entity's name ("NUEVOS ACTIVE CONSULTING S.A." instead
    of "ACTIVE CONSULTING S.A.")."""
    pdf = require_fixture(FIXTURES / "2026-05-20-segunda.pdf")
    items = GacetaParser(SEGUNDA).split(str(pdf), pages=[33])
    entities = [i.entity for i in items]
    assert "ACTIVE CONSULTING S.A." in entities
    assert not any(e.startswith("NUEVOS") for e in entities)


def test_bare_nuevos_block_is_not_dropped_pages_64_66() -> None:
    """nacion-qa-segunda-tablas-1 (GT=3): the "NUEVOS" partidos-políticos block on
    pp. 65-66 has the label as its only heading. The old span_filter dropped the
    label, the block lost its entity and the splitter discarded it with its table
    (QA 11/12). It must survive as its own item with the table content."""
    pdf = require_fixture(FIXTURES / "2026-05-20-segunda.pdf")
    items = GacetaParser(SEGUNDA).split(str(pdf), pages=[64, 65, 66])
    assert len(items) == 3
    nuevos = [i for i in items if i.entity == "NUEVOS"]
    assert len(nuevos) == 1
    assert "|" in nuevos[0].body and "---" in nuevos[0].body


def test_no_entity_keeps_a_glued_label_prefix_full_pdf() -> None:
    """Across the whole 2026-05-20 segunda, labels glued to a real name are stripped
    and bare-label blocks are kept (284 items; was 281 with the old filter)."""
    pdf = require_fixture(FIXTURES / "2026-05-20-segunda.pdf")
    items = GacetaParser(SEGUNDA).split(str(pdf))
    assert not any(i.entity.startswith(("NUEVOS ", "ANTERIORES ")) for i in items)
    assert sum(1 for i in items if i.entity in ("NUEVOS", "ANTERIORES")) >= 3
    assert len(items) == 284
