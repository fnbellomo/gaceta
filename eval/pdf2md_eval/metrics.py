"""Text-fidelity metrics: CER/WER against ground truth, plus a reading-order score.

CER/WER operate on normalized plain text (markdown syntax and whitespace stripped) so
candidates aren't penalized for using '#' vs '##' or different line-wrapping - only for
actually getting the words wrong or in the wrong order.

Table markup is normalized away too: MinerU emits raw HTML tables (`<table><td>...`)
while Docling/Gemini emit Markdown pipe-tables for the exact same cell data. Fase 2
found this made CER punish MinerU's table pages for a formatting choice, not for
getting the data wrong (see pdf2md_eval/results/fase2_findings.md) - both forms are
reduced to their cell text here so tables compare on content, not markup.
"""

from __future__ import annotations

import re

import Levenshtein

_MD_HEADER_RE = re.compile(r"^#{1,6}\s*", re.MULTILINE)
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_MD_TABLE_SEPARATOR_RE = re.compile(
    r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$", re.MULTILINE
)
_WHITESPACE_RE = re.compile(r"\s+")
_MIN_PARAGRAPH_LEN = 20


def normalize_text(text: str) -> str:
    """Strip markdown/HTML table and header markup, collapse whitespace to single spaces."""
    text = _MD_HEADER_RE.sub("", text)
    text = _HTML_TAG_RE.sub(" ", text)
    text = _MD_TABLE_SEPARATOR_RE.sub(" ", text)
    text = text.replace("|", " ")
    return _WHITESPACE_RE.sub(" ", text).strip()


def cer(reference: str, hypothesis: str) -> float:
    """Character error rate: Levenshtein distance / len(reference), normalized text."""
    ref = normalize_text(reference)
    hyp = normalize_text(hypothesis)
    if not ref:
        return 0.0 if not hyp else 1.0
    return Levenshtein.distance(ref, hyp) / len(ref)


def wer(reference: str, hypothesis: str) -> float:
    """Word error rate: Levenshtein distance over word sequences / word count."""
    ref_words = normalize_text(reference).split(" ")
    hyp_words = normalize_text(hypothesis).split(" ")
    ref_words = [w for w in ref_words if w]
    hyp_words = [w for w in hyp_words if w]
    if not ref_words:
        return 0.0 if not hyp_words else 1.0

    vocab: dict[str, str] = {}

    def encode(words: list[str]) -> str:
        for w in words:
            if w not in vocab:
                vocab[w] = chr(len(vocab))
        return "".join(vocab[w] for w in words)

    return Levenshtein.distance(encode(ref_words), encode(hyp_words)) / len(ref_words)


def _paragraphs(text: str) -> list[str]:
    parts = [normalize_text(p) for p in re.split(r"\n\s*\n", text)]
    return [p for p in parts if len(p) >= _MIN_PARAGRAPH_LEN]


def reading_order_score(reference: str, hypothesis: str) -> float | None:
    """
    Fraction of reference paragraphs whose matched hypothesis paragraph appears in the
    same relative order (via longest increasing subsequence of matched indices).

    Matching is greedy by descending similarity with one-to-one assignment (a
    hypothesis paragraph can match at most one reference paragraph) - this avoids two
    near-identical or repeated reference paragraphs (e.g. two "Ejercicio: 2026" lines
    in different items) collapsing onto the same hypothesis index, which would make an
    otherwise-identical text look out of order under a naive independent-argmax match.

    Returns None when there are fewer than 2 reference paragraphs to order (score is
    undefined, not zero - a single-paragraph page can't have an order error).
    """
    ref_paragraphs = _paragraphs(reference)
    hyp_paragraphs = _paragraphs(hypothesis)
    if len(ref_paragraphs) < 2 or not hyp_paragraphs:
        return None

    candidates = []
    for ref_idx, ref_p in enumerate(ref_paragraphs):
        for hyp_idx, hyp_p in enumerate(hyp_paragraphs):
            distance = Levenshtein.distance(ref_p, hyp_p)
            ratio = 1 - distance / max(len(ref_p), len(hyp_p), 1)
            if ratio >= 0.5:
                candidates.append((ratio, ref_idx, hyp_idx))
    candidates.sort(key=lambda c: c[0], reverse=True)

    matched: dict[int, int] = {}
    used_hyp_indices: set[int] = set()
    for _ratio, ref_idx, hyp_idx in candidates:
        if ref_idx in matched or hyp_idx in used_hyp_indices:
            continue
        matched[ref_idx] = hyp_idx
        used_hyp_indices.add(hyp_idx)

    if len(matched) < 2:
        return None

    matched_sequence = [matched[ref_idx] for ref_idx in sorted(matched)]
    lis_length = _longest_increasing_subsequence_length(matched_sequence)
    return lis_length / len(ref_paragraphs)


def _longest_increasing_subsequence_length(sequence: list[int]) -> int:
    tails: list[int] = []
    for value in sequence:
        lo, hi = 0, len(tails)
        while lo < hi:
            mid = (lo + hi) // 2
            if tails[mid] < value:
                lo = mid + 1
            else:
                hi = mid
        if lo == len(tails):
            tails.append(value)
        else:
            tails[lo] = value
    return len(tails)


def evaluate(reference: str, hypothesis: str) -> dict[str, float | None]:
    return {
        "cer": cer(reference, hypothesis),
        "wer": wer(reference, hypothesis),
        "reading_order_score": reading_order_score(reference, hypothesis),
    }
