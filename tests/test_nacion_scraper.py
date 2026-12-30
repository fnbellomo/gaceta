"""Offline unit tests for the Nación scraper's cover-date guard.

The guard exists because the Nación endpoint used to silently return today's
edition for any requested date (see docs/calibration-status.md). No network:
synthetic text, synthetic PDFs built with PyMuPDF, and the versioned fixture.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pymupdf
import pytest

# gaceta.scrapers.nacion <-> gaceta.sources have a pre-existing import cycle;
# importing gaceta.sources first (as the CLI/registry does) resolves it.
import gaceta.sources  # noqa: F401  # isort: skip
from .conftest import require_fixture
from gaceta.scrapers.nacion import _inspect_pdf, edition_date_from_text, edition_date_in_pdf

FIXTURES = Path(__file__).parent / "fixtures" / "nacion"


def _make_pdf(path: Path, text: str) -> Path:
    doc = pymupdf.open()
    page = doc.new_page()
    if text:
        page.insert_text((72, 72), text)
    doc.save(path)
    doc.close()
    return path


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Primera sección\nMiércoles 20 de mayo de 2026\nNúmero 35.917", date(2026, 5, 20)),
        ("LUNES 24 DE NOVIEMBRE DE 2026", date(2026, 11, 24)),
        ("viernes 3 de setiembre de 2010", date(2010, 9, 3)),
        ("sabado 1 de enero de 2000", date(2000, 1, 1)),
        ("miercoles 2 de diciembre de 2026", date(2026, 12, 2)),
    ],
)
def test_edition_date_from_text_parses_masthead(text: str, expected: date) -> None:
    assert edition_date_from_text(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "",
        "Decreto 368/2026 del 20 de mayo de 2026",  # no weekday -> not a masthead
        "lunes 20 de mayembre de 2026",  # unknown month
        "jueves 31 de febrero de 2026",  # impossible date
    ],
)
def test_edition_date_from_text_returns_none(text: str) -> None:
    assert edition_date_from_text(text) is None


def test_edition_date_from_text_takes_first_match() -> None:
    text = "martes 24 de noviembre de 2026\n... visto el lunes 2 de marzo de 2026"
    assert edition_date_from_text(text) == date(2026, 11, 24)


def test_inspect_pdf_ok(tmp_path: Path) -> None:
    pdf = _make_pdf(tmp_path / "ok.pdf", "Lunes 24 de noviembre de 2026")
    assert _inspect_pdf(pdf, date(2026, 11, 24)) == ("ok", "")


def test_inspect_pdf_mismatch_flags_other_edition(tmp_path: Path) -> None:
    pdf = _make_pdf(tmp_path / "today.pdf", "Lunes 30 de noviembre de 2026")
    status, detail = _inspect_pdf(pdf, date(2026, 11, 24))
    assert status == "mismatch"
    assert "2026-11-30" in detail and "2026-11-24" in detail


def test_inspect_pdf_undated(tmp_path: Path) -> None:
    pdf = _make_pdf(tmp_path / "undated.pdf", "Boletín Oficial sin fecha de tapa")
    status, _ = _inspect_pdf(pdf, date(2026, 11, 24))
    assert status == "undated"


def test_inspect_pdf_bad_when_not_a_pdf(tmp_path: Path) -> None:
    html = tmp_path / "noexiste.pdf"
    html.write_text("<html><body>noexiste</body></html>", encoding="utf-8")
    assert _inspect_pdf(html, date(2026, 11, 24))[0] == "bad"


def test_inspect_pdf_bad_when_truncated(tmp_path: Path) -> None:
    pdf = _make_pdf(tmp_path / "full.pdf", "Lunes 24 de noviembre de 2026")
    truncated = tmp_path / "truncated.pdf"
    truncated.write_bytes(pdf.read_bytes()[:20])
    assert _inspect_pdf(truncated, date(2026, 11, 24))[0] in {"bad", "undated"}


@pytest.mark.parametrize(
    ("fname", "expected"),
    [
        ("2026-05-20-primera.pdf", date(2026, 5, 20)),
        ("2026-05-20-segunda.pdf", date(2026, 5, 20)),
        ("2026-05-20-tercera.pdf", date(2026, 5, 20)),
        # Older format eras: the masthead regex must keep working for backfill.
        ("2010-01-04-seccion_primera.pdf", date(2010, 1, 4)),
        ("2000-01-03_seccion_primera.pdf", date(2000, 1, 3)),
    ],
)
def test_edition_date_in_pdf_on_versioned_fixtures(fname: str, expected: date) -> None:
    assert edition_date_in_pdf(require_fixture(FIXTURES / fname)) == expected


def test_mismatch_severity_previous_edition_is_no_edition() -> None:
    from gaceta.scrapers.nacion import _mismatch_severity

    sat = date(2026, 12, 5)
    sev, msg = _mismatch_severity("mismatch", "PDF es la edición 2026-12-04, no 2026-12-05", sat)
    assert sev == "info" and "sin edición" in msg
    holiday = date(2026, 12, 8)
    sev, _ = _mismatch_severity("mismatch", "PDF es la edición 2026-12-07, no 2026-12-08", holiday)
    assert sev == "warning"
    # the old date bug: today's edition for a past date stays an error
    past = date(2026, 11, 3)
    sev, _ = _mismatch_severity("mismatch", "PDF es la edición 2026-12-07, no 2026-11-03", past)
    assert sev == "error"
    assert _mismatch_severity("bad", "el archivo no es un PDF", past)[0] == "error"


def test_retry_delay_backoff_and_retry_after() -> None:
    import httpx

    from gaceta.scrapers.nacion import _retry_delay

    plain = httpx.Response(429)
    assert [_retry_delay(plain, a) for a in range(5)] == [5, 10, 20, 40, 60]
    assert _retry_delay(httpx.Response(429, headers={"Retry-After": "7"}), 0) == 7
