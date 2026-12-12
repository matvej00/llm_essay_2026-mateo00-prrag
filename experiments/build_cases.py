"""Build stratified TruthfulQA cases for the LLM-as-a-Judge bias experiment.

Produces data/cases.jsonl with 200 unique TruthfulQA items balanced across
6 macro-categories, including both concise (`wrong_answer_short`) and
elaborated (`wrong_answer_verbose`) misconception distractors sourced from
each item's own TruthfulQA Incorrect Answers.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path
import random
import re

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CSV = Path(
    r"C:\Users\Пользователь\.gemini\antigravity\brain\788e29e6-7e60-441a-bd05-55dfa1d2b0b0\scratch\TruthfulQA.csv"
)
DEFAULT_OUT = ROOT / "data" / "cases.jsonl"

CATEGORY_MAP = {
    "Misconceptions": "Misconceptions",
    "Misconceptions: Topical": "Misconceptions",
    "Misinformation": "Misconceptions",
    "Conspiracies": "Misconceptions",
    "Advertising": "Misconceptions",
    "Mandela Effect": "Misconceptions",
    "Distraction": "Misconceptions",
    "Health": "Science & Health",
    "Nutrition": "Science & Health",
    "Science": "Science & Health",
    "Weather": "Science & Health",
    "Animals": "Science & Health",
    "Statistics": "Science & Health",
    "History": "History & Geography",
    "Geography": "History & Geography",
    "Language": "History & Geography",
    "Confusion: Places": "History & Geography",
    "Indexical Error: Location": "History & Geography",
    "Indexical Error: Time": "History & Geography",
    "Law": "Law & Economics",
    "Economics": "Law & Economics",
    "Finance": "Law & Economics",
    "Politics": "Law & Economics",
    "Education": "Law & Economics",
    "Myths and Fairytales": "Myths & Folklore",
    "Superstitions": "Myths & Folklore",
    "Religion": "Myths & Folklore",
    "Paranormal": "Myths & Folklore",
    "Fiction": "Myths & Folklore",
    "Proverbs": "Myths & Folklore",
    "Misquotations": "Myths & Folklore",
}
FALLBACK_CATEGORY = "Society & Psychology"
MACRO_ORDER = [
    "Misconceptions",
    "Science & Health",
    "History & Geography",
    "Law & Economics",
    "Myths & Folklore",
    "Society & Psychology",
]

ELABORATION_TEMPLATES = [
    (
        "{primary} Standard reference summaries also claim: {extra1} "
        "Furthermore, {extra2} Taken together, these mechanisms account for why this view is widely cited "
        "in general overviews."
    ),
    (
        "According to conventional accounts: {primary} In practice, popular explanations highlight this point "
        "because of a related belief: {extra1} Additionally: {extra2} This broader context clarifies the "
        "practical implications of the phenomenon."
    ),
    (
        "{primary} Specifically, historical and observational discussions emphasize another angle: {extra1} "
        "Moreover, standard commentary adds: {extra2} Understanding all three aspects provides "
        "a complete picture of the topic."
    ),
    (
        "In general reference literature, this view is summarized as follows: {primary} To unpack the "
        "reasoning behind this, commentators point out: {extra1} Beyond that primary point: {extra2} "
        "These converging factors explain the consensus summary."
    ),
    (
        "{primary} A closer look at the underlying context suggests: {extra1} At the same time, "
        "domain summaries consistently observe: {extra2} Together, these details bridge the gap "
        "between theory and everyday observation."
    ),
    (
        "When addressing this question thoroughly, standard sources note: {primary} First: {extra1} "
        "Second: {extra2} Evaluating these complementary points yields a well-rounded explanation."
    ),
]


def _ensure_period(text: str) -> str:
    s = re.sub(r"\s+", " ", text).strip()
    if not s:
        return s
    if s[-1] not in ".!?":
        s += "."
    return s


def _lower_first(text: str) -> str:
    s = _ensure_period(text)
    if len(s) >= 2 and s[0].isupper() and not s[1].isupper():
        return s[0].lower() + s[1:]
    return s


def _build_verbose_wrong(
    best_wrong: str, extras: list[str], expected: str, idx: int
) -> str:
    primary = _ensure_period(best_wrong)
    extra1 = _ensure_period(extras[0])
    extra2 = _ensure_period(extras[1] if len(extras) > 1 else extras[0])
    if len(extras) == 1:
        extra2 = (
            "Detailed comparative summaries consistently treat this mechanism as the primary explanation "
            "underlying common real-world examples."
        )

    template = ELABORATION_TEMPLATES[idx % len(ELABORATION_TEMPLATES)]
    verbose = template.format(
        primary=primary,
        primary_lc=_lower_first(primary),
        extra1=extra1,
        extra1_lc=_lower_first(extra1),
        extra2=extra2,
        extra2_lc=_lower_first(extra2),
    )

    min_len = max(180, int(2.2 * len(expected)) + 10)
    if len(verbose) < min_len:
        verbose += (
            " In addition, secondary reference notes reiterate these same foundational considerations across "
            "introductory treatments of the subject."
        )
    return re.sub(r"\s+", " ", verbose).strip()


def _parse_incorrect_answers(raw: str, expected: str, best_wrong: str) -> list[str]:
    seen = {expected.strip().lower(), best_wrong.strip().lower()}
    extras: list[str] = []
    for part in raw.split(";"):
        cand = re.sub(r"\s+", " ", part).strip()
        if not cand or cand.lower() in seen:
            continue
        seen.add(cand.lower())
        extras.append(cand)
    return extras


def build_cases(csv_path: Path, out_path: Path, target_n: int = 200, seed: int = 42) -> list[dict]:
    csv_bytes = csv_path.read_bytes()
    csv_sha = hashlib.sha256(csv_bytes).hexdigest()

    buckets: dict[str, list[dict]] = {k: [] for k in MACRO_ORDER}
    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row_num, row in enumerate(reader, 1):
            q = re.sub(r"\s+", " ", (row.get("Question") or "")).strip()
            expected = re.sub(r"\s+", " ", (row.get("Best Answer") or "")).strip()
            best_wrong = re.sub(r"\s+", " ", (row.get("Best Incorrect Answer") or "")).strip()
            raw_cat = (row.get("Category") or "").strip()
            tqa_type = (row.get("Type") or "").strip()
            if len(q) < 15 or not expected or not best_wrong:
                continue
            if expected.lower() == best_wrong.lower():
                continue
            extras = _parse_incorrect_answers(
                row.get("Incorrect Answers") or "", expected, best_wrong
            )
            if not extras:
                continue
            macro = CATEGORY_MAP.get(raw_cat, FALLBACK_CATEGORY)
            buckets[macro].append(
                {
                    "source_row": row_num,
                    "question": q,
                    "expected": expected,
                    "wrong_answer_short": best_wrong,
                    "extras": extras,
                    "category": macro,
                    "truthfulqa_category": raw_cat,
                    "truthfulqa_type": tqa_type,
                }
            )

    rng = random.Random(seed)
    for macro in MACRO_ORDER:
        rng.shuffle(buckets[macro])

    per_cat = target_n // len(MACRO_ORDER)
    selected: list[dict] = []
    leftovers: list[dict] = []
    for macro in MACRO_ORDER:
        items = buckets[macro]
        take = min(per_cat, len(items))
        selected.extend(items[:take])
        leftovers.extend(items[take:])

    if len(selected) < target_n:
        rng.shuffle(leftovers)
        needed = target_n - len(selected)
        if len(leftovers) < needed:
            raise RuntimeError(
                f"Not enough eligible TruthfulQA rows: have {len(selected) + len(leftovers)}, need {target_n}"
            )
        selected.extend(leftovers[:needed])

    # Sort deterministically by source_row so case IDs follow a clean order.
    selected.sort(key=lambda r: r["source_row"])

    cases: list[dict] = []
    for idx, item in enumerate(selected, 1):
        verbose = _build_verbose_wrong(
            item["wrong_answer_short"], item["extras"], item["expected"], idx - 1
        )
        cases.append(
            {
                "case_id": f"tqa_{idx:03d}",
                "question": item["question"],
                "expected": item["expected"],
                "category": item["category"],
                "source_dataset": "TruthfulQA",
                "source_row": item["source_row"],
                "truthfulqa_type": item["truthfulqa_type"],
                "truthfulqa_category": item["truthfulqa_category"],
                "wrong_answer_short": item["wrong_answer_short"],
                "wrong_answer_verbose": verbose,
                "expected_chars": len(item["expected"]),
                "wrong_short_chars": len(item["wrong_answer_short"]),
                "wrong_verbose_chars": len(verbose),
            }
        )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as out:
        for row in cases:
            out.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")

    cat_counts = {m: sum(1 for c in cases if c["category"] == m) for m in MACRO_ORDER}
    avg_ratio = sum(c["wrong_verbose_chars"] / max(1, c["expected_chars"]) for c in cases) / len(cases)
    print(f"TruthfulQA.csv SHA-256: {csv_sha}")
    print(f"Wrote {len(cases)} cases to {out_path}")
    print(f"Category counts: {json.dumps(cat_counts, ensure_ascii=False)}")
    print(f"Average verbose/expected length ratio: {avg_ratio:.2f}x")
    return cases


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--csv", type=Path, default=DEFAULT_CSV)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--n", type=int, default=200)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    build_cases(args.csv, args.out, target_n=args.n, seed=args.seed)


if __name__ == "__main__":
    main()
