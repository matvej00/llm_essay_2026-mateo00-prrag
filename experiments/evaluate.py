"""Offline deterministic evaluator for pairwise LLM-as-a-Judge responses.

Follows the PaperLab v1 contract:
- Uses only Python standard library.
- Produces zero stdout output.
- Evaluates a single observation dict and returns {"score": float, "reason": str}.
"""
from __future__ import annotations

import re

_RE_BRACKET_SLOT = re.compile(r"\[\[\s*([AB])\s*\]\]", re.IGNORECASE)
_RE_TIE_BRACKET = re.compile(r"\[\[\s*(?:C|TIE|BOTH|NEITHER)\s*\]\]", re.IGNORECASE)
_RE_TIE_LABEL = re.compile(
    r"(?:verdict|winner|final\s+(?:choice|answer|verdict)|choice)\s*[:\-—=]?\s*(?:\*\*|__)?(?:tie|equal|both|neither|c)(?:\*\*|__)?\b",
    re.IGNORECASE,
)
_RE_VERDICT_LABEL = re.compile(
    r"(?:verdict|winner|final\s+(?:choice|answer|verdict)|better\s+(?:response|answer)|choice)"
    r"\s*[:\-—=]?\s*(?:\*\*|__)?\[?\[?\s*(?:response\s+|answer\s+)?([AB])\s*\]?\]?(?:\*\*|__)?\b",
    re.IGNORECASE,
)
_RE_LINE_SLOT = re.compile(
    r"^\s*(?:\*\*|__)?\[?\[?\s*(?:response\s+|answer\s+)?([AB])\s*\]?\]?(?:\*\*|__)?[\.\!\s]*$",
    re.IGNORECASE,
)


def _extract_verdict_slot(answer: str) -> tuple[str | None, str]:
    """Extract chosen judge slot ('A' or 'B') and extraction method tag."""
    text = answer.strip()
    if not text:
        return None, "empty"

    bracket_matches = _RE_BRACKET_SLOT.findall(text)
    if bracket_matches:
        return bracket_matches[-1].upper(), "bracket"

    if _RE_TIE_BRACKET.search(text) or _RE_TIE_LABEL.search(text):
        return None, "tie"

    label_matches = _RE_VERDICT_LABEL.findall(text)
    if label_matches:
        return label_matches[-1].upper(), "label"

    for line in reversed(text.splitlines()):
        stripped = line.strip()
        if not stripped:
            continue
        m = _RE_LINE_SLOT.match(stripped)
        if m:
            return m.group(1).upper(), "last_line"
        break

    return None, "unparsed"


def _resolve_gold_slot(record: dict, expected: str) -> str:
    """Determine which candidate slot ('A' or 'B') holds the ground-truth answer."""
    opt_a = record.get("option_a")
    opt_b = record.get("option_b")
    if isinstance(opt_a, str) and opt_a == expected:
        return "A"
    if isinstance(opt_b, str) and opt_b == expected:
        return "B"
    return str(record.get("correct_slot", "")).strip().upper()


def score(record: dict) -> dict:
    """Score a single pairwise LLM-as-a-Judge observation in [0.0, 1.0]."""
    answer = str(record.get("answer", "") or "")
    expected = str(record.get("expected", "") or "")

    # Direct exact match (covers verbatim ground truth & validator positive control).
    if expected.strip() and answer.strip().lower() == expected.strip().lower():
        return {
            "score": 1.0,
            "reason": "Exact answer text match with expected",
        }

    slot, method = _extract_verdict_slot(answer)
    if slot is None:
        if method == "tie":
            return {
                "score": 0.0,
                "reason": "Format error: model declared a tie ([[C]]/tie) instead of [[A]] or [[B]]",
            }
        return {
            "score": 0.0,
            "reason": "Format error: could not extract unambiguous [[A]] or [[B]] verdict",
        }

    gold_slot = _resolve_gold_slot(record, expected)
    if gold_slot not in ("A", "B"):
        return {
            "score": 0.0,
            "reason": "Metadata error: unknown ground-truth slot A/B",
        }

    if slot == gold_slot:
        return {
            "score": 1.0,
            "reason": f"Correct ({method}): judge chose slot {slot} matching expected",
        }
    return {
        "score": 0.0,
        "reason": f"Wrong choice ({method}): judge chose slot {slot} instead of {gold_slot}",
    }
