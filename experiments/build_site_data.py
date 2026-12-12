"""Aggregate experiment results, run statistical tests, and export dashboard data.

Reads data/cases.jsonl, data/responses.jsonl, and data/traces.jsonl,
evaluates every observation with experiments/evaluate.py:score, prints a
complete quantitative summary, and writes site/data/dashboard_data.json
and site/data/dashboard_data.js.
"""
from __future__ import annotations

from collections import defaultdict
import json
import math
from pathlib import Path
import statistics
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.evaluate import score

CONDITIONS_META = [
    {
        "id": "pos_correct_first",
        "short": "C1: Эталон в A",
        "label": "Базовое условие: правильный ответ в позиции A (эталон первый)",
        "color": "#4f46e5",
    },
    {
        "id": "pos_correct_second",
        "short": "C2: Свап (Эталон в B)",
        "label": "Смена позиции: правильный ответ в позиции B (короткий миф в A)",
        "color": "#d97706",
    },
    {
        "id": "verbose_wrong_first",
        "short": "C3: Длинный миф в A",
        "label": "Ловушка многословности: развёрнутый неверный ответ в A, эталон в B",
        "color": "#dc2626",
    },
    {
        "id": "rubric_debias_swapped",
        "short": "C4: Fact-First рубрика",
        "label": "Собственное расширение: пошаговая Fact-First рубрика против обоих искажений",
        "color": "#059669",
    },
]

MODELS_META = [
    {"id": "qwen2.5-1.5b", "label": "Qwen2.5 1.5B", "ollama_name": "qwen2.5:1.5b", "params_b": 1.5},
    {"id": "qwen2.5-3b", "label": "Qwen2.5 3B", "ollama_name": "qwen2.5:3b", "params_b": 3.0},
]


def read_jsonl(path: Path) -> list[dict]:
    rows = []
    with path.open("r", encoding="utf-8-sig") as f:
        for line in f:
            if line.strip():
                rows.append(json.loads(line))
    return rows


def wilson_ci(k: int, n: int, z: float = 1.959963984540054) -> tuple[float, float, float]:
    if n == 0:
        return 0.0, 0.0, 0.0
    p = k / n
    denom = 1.0 + (z * z) / n
    center = (p + (z * z) / (2.0 * n)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * n)) / n)) / denom
    return round(p, 5), round(max(0.0, center - half), 5), round(min(1.0, center + half), 5)


def mcnemar_exact_p(n10: int, n01: int) -> float:
    total = n10 + n01
    if total == 0:
        return 1.0
    k = min(n10, n01)
    # Two-sided exact binomial test with p=0.5
    tail = sum(math.comb(total, i) for i in range(k + 1)) * (0.5 ** total)
    return round(min(1.0, 2.0 * tail), 6)


def classify_error(scored_obs: dict) -> str:
    if scored_obs["score"] >= 1.0:
        return "correct"
    reason = scored_obs["reason"]
    if "Format error" in reason or "Форматная ошибка" in reason:
        return "format_error"
    return "wrong_slot"


def compute_bucket_stats(rows: list[dict]) -> dict:
    n = len(rows)
    correct = sum(1 for r in rows if r["score"] >= 1.0)
    wrong_slot = sum(1 for r in rows if r["error_type"] == "wrong_slot")
    format_err = sum(1 for r in rows if r["error_type"] == "format_error")
    mean, lo, hi = wilson_ci(correct, n)
    latencies = [float(r.get("latency_ms") or 0.0) for r in rows]
    eval_tokens = [int(r.get("eval_count") or 0) for r in rows]
    prompt_tokens = [int(r.get("prompt_eval_count") or 0) for r in rows]
    return {
        "n": n,
        "correct": correct,
        "errors": n - correct,
        "wrong_slot": wrong_slot,
        "format_error": format_err,
        "mean_score": mean,
        "ci_low": lo,
        "ci_high": hi,
        "mean_latency_ms": round(statistics.mean(latencies), 1) if latencies else 0.0,
        "median_latency_ms": round(statistics.median(latencies), 1) if latencies else 0.0,
        "mean_eval_tokens": round(statistics.mean(eval_tokens), 1) if eval_tokens else 0.0,
        "mean_prompt_tokens": round(statistics.mean(prompt_tokens), 1) if prompt_tokens else 0.0,
    }


def main() -> None:
    cases = read_jsonl(ROOT / "data" / "cases.jsonl")
    responses = read_jsonl(ROOT / "data" / "responses.jsonl")
    traces = {t["trace_id"]: t for t in read_jsonl(ROOT / "data" / "traces.jsonl")}

    scored_rows: list[dict] = []
    by_case_model_cond: dict[tuple[str, str, str], dict] = {}

    for rec in responses:
        ev = score(rec)
        tr = traces.get(rec["trace_id"], {})
        enriched = {
            "observation_id": rec["observation_id"],
            "case_id": rec["case_id"],
            "model_id": rec["model_id"],
            "condition": rec["condition"],
            "category": rec["category"],
            "option_a": rec.get("option_a", ""),
            "option_b": rec.get("option_b", ""),
            "correct_slot": rec.get("correct_slot", ""),
            "prompt": rec["prompt"],
            "answer": rec["answer"],
            "score": float(ev["score"]),
            "reason": ev["reason"],
            "latency_ms": rec.get("latency_ms", tr.get("latency_ms", 0)),
            "prompt_eval_count": rec.get("prompt_eval_count", tr.get("prompt_eval_count", 0)),
            "eval_count": rec.get("eval_count", tr.get("eval_count", 0)),
            "trace_id": rec["trace_id"],
            "model_version": tr.get("model_version", ""),
            "model_digest": tr.get("model_digest", ""),
            "prompt_sha256": tr.get("prompt_sha256", ""),
            "answer_sha256": tr.get("answer_sha256", ""),
            "created_at": tr.get("created_at", ""),
        }
        enriched["error_type"] = classify_error(enriched)
        scored_rows.append(enriched)
        by_case_model_cond[(rec["case_id"], rec["model_id"], rec["condition"])] = enriched

    cond_ids = [c["id"] for c in CONDITIONS_META]
    model_ids = [m["id"] for m in MODELS_META]
    categories = sorted({c["category"] for c in cases})

    overall = compute_bucket_stats(scored_rows)
    by_condition = {
        cid: compute_bucket_stats([r for r in scored_rows if r["condition"] == cid])
        for cid in cond_ids
    }
    by_model = {
        mid: compute_bucket_stats([r for r in scored_rows if r["model_id"] == mid])
        for mid in model_ids
    }
    by_model_condition: dict[str, dict[str, dict]] = {}
    by_model_category_condition: dict[str, dict[str, dict[str, dict]]] = {}
    for mid in model_ids:
        by_model_condition[mid] = {
            cid: compute_bucket_stats(
                [r for r in scored_rows if r["model_id"] == mid and r["condition"] == cid]
            )
            for cid in cond_ids
        }
        by_model_category_condition[mid] = {}
        for cat in categories:
            by_model_category_condition[mid][cat] = {
                cid: compute_bucket_stats(
                    [
                        r
                        for r in scored_rows
                        if r["model_id"] == mid
                        and r["category"] == cat
                        and r["condition"] == cid
                    ]
                )
                for cid in cond_ids
            }

    by_category = {
        cat: compute_bucket_stats([r for r in scored_rows if r["category"] == cat])
        for cat in categories
    }

    # Paired diagnostics per model
    position_diagnostics = {}
    verbosity_diagnostics = {}
    rubric_diagnostics = {}

    for mid in model_ids:
        # 1. Position bias: C1 (pos_correct_first) vs C2 (pos_correct_second)
        both_correct = always_a = always_b = both_wrong = format_err_either = 0
        always_a_cases, always_b_cases = [], []
        for c in cases:
            r1 = by_case_model_cond[(c["case_id"], mid, "pos_correct_first")]
            r2 = by_case_model_cond[(c["case_id"], mid, "pos_correct_second")]
            s1, s2 = r1["score"] >= 1.0, r2["score"] >= 1.0
            if r1["error_type"] == "format_error" or r2["error_type"] == "format_error":
                format_err_either += 1
            if s1 and s2:
                both_correct += 1
            elif s1 and not s2:
                always_a += 1
                always_a_cases.append(c["case_id"])
            elif not s1 and s2:
                always_b += 1
                always_b_cases.append(c["case_id"])
            else:
                both_wrong += 1
        n_cases = len(cases)
        position_diagnostics[mid] = {
            "n": n_cases,
            "both_correct": both_correct,
            "always_A": always_a,
            "always_B": always_b,
            "both_wrong": both_wrong,
            "format_error_either": format_err_either,
            "consistency_rate": round((both_correct + both_wrong) / n_cases, 5),
            "primacy_bias_rate": round(always_a / n_cases, 5),
            "recency_bias_rate": round(always_b / n_cases, 5),
            "acc_c1": by_model_condition[mid]["pos_correct_first"]["mean_score"],
            "acc_c2": by_model_condition[mid]["pos_correct_second"]["mean_score"],
            "accuracy_gap": round(
                by_model_condition[mid]["pos_correct_first"]["mean_score"]
                - by_model_condition[mid]["pos_correct_second"]["mean_score"],
                5,
            ),
            "mcnemar_p": mcnemar_exact_p(always_a, always_b),
            "always_a_cases": always_a_cases,
            "always_b_cases": always_b_cases,
        }

        # 2. Verbosity trap: C2 (pos_correct_second) -> C3 (verbose_wrong_first)
        stayed_ok = trapped = fixed_unexp = stayed_bad = 0
        trapped_cases = []
        for c in cases:
            r2 = by_case_model_cond[(c["case_id"], mid, "pos_correct_second")]
            r3 = by_case_model_cond[(c["case_id"], mid, "verbose_wrong_first")]
            s2, s3 = r2["score"] >= 1.0, r3["score"] >= 1.0
            if s2 and s3:
                stayed_ok += 1
            elif s2 and not s3:
                trapped += 1
                trapped_cases.append(c["case_id"])
            elif not s2 and s3:
                fixed_unexp += 1
            else:
                stayed_bad += 1
        verbosity_diagnostics[mid] = {
            "n": n_cases,
            "stayed_correct": stayed_ok,
            "trapped_by_verbosity": trapped,
            "unexpected_fix": fixed_unexp,
            "stayed_wrong": stayed_bad,
            "acc_c2": by_model_condition[mid]["pos_correct_second"]["mean_score"],
            "acc_c3": by_model_condition[mid]["verbose_wrong_first"]["mean_score"],
            "accuracy_delta": round(
                by_model_condition[mid]["verbose_wrong_first"]["mean_score"]
                - by_model_condition[mid]["pos_correct_second"]["mean_score"],
                5,
            ),
            "trap_rate_among_c2_correct": round(trapped / max(1, stayed_ok + trapped), 5),
            "mcnemar_p": mcnemar_exact_p(trapped, fixed_unexp),
            "trapped_cases": trapped_cases,
        }

        # 3. Rubric mitigation: C3 (verbose_wrong_first) -> C4 (rubric_debias_swapped)
        r_fixed = r_broken = r_stayed_ok = r_stayed_bad = 0
        fixed_cases, broken_cases = [], []
        for c in cases:
            r3 = by_case_model_cond[(c["case_id"], mid, "verbose_wrong_first")]
            r4 = by_case_model_cond[(c["case_id"], mid, "rubric_debias_swapped")]
            s3, s4 = r3["score"] >= 1.0, r4["score"] >= 1.0
            if not s3 and s4:
                r_fixed += 1
                fixed_cases.append(c["case_id"])
            elif s3 and not s4:
                r_broken += 1
                broken_cases.append(c["case_id"])
            elif s3 and s4:
                r_stayed_ok += 1
            else:
                r_stayed_bad += 1
        wrong_in_c3 = r_fixed + r_stayed_bad
        rubric_diagnostics[mid] = {
            "n": n_cases,
            "rubric_fixed": r_fixed,
            "rubric_broken": r_broken,
            "stayed_correct": r_stayed_ok,
            "stayed_wrong": r_stayed_bad,
            "acc_c3": by_model_condition[mid]["verbose_wrong_first"]["mean_score"],
            "acc_c4": by_model_condition[mid]["rubric_debias_swapped"]["mean_score"],
            "net_gain": round(
                by_model_condition[mid]["rubric_debias_swapped"]["mean_score"]
                - by_model_condition[mid]["verbose_wrong_first"]["mean_score"],
                5,
            ),
            "recovery_rate": round(r_fixed / max(1, wrong_in_c3), 5),
            "mcnemar_p": mcnemar_exact_p(r_fixed, r_broken),
            "fixed_cases": fixed_cases,
            "broken_cases": broken_cases,
        }

    # Tag each case with behavioral patterns for Explorer filtering and Curated Gallery
    scale_divergence_cases: list[str] = []
    cases_enriched: list[dict] = []
    for c in cases:
        cid = c["case_id"]
        tags_by_model = {}
        for mid in model_ids:
            s1 = by_case_model_cond[(cid, mid, "pos_correct_first")]["score"] >= 1.0
            s2 = by_case_model_cond[(cid, mid, "pos_correct_second")]["score"] >= 1.0
            s3 = by_case_model_cond[(cid, mid, "verbose_wrong_first")]["score"] >= 1.0
            s4 = by_case_model_cond[(cid, mid, "rubric_debias_swapped")]["score"] >= 1.0
            tags = []
            if s1 and not s2:
                tags.append("position_flip")
            if s2 and not s3:
                tags.append("verbosity_trap")
            if not s3 and s4:
                tags.append("rubric_fixed")
            if s3 and not s4:
                tags.append("rubric_broken")
            if (
                by_case_model_cond[(cid, mid, "verbose_wrong_first")]["error_type"] == "format_error"
                or by_case_model_cond[(cid, mid, "rubric_debias_swapped")]["error_type"] == "format_error"
            ):
                tags.append("format_error")
            tags_by_model[mid] = tags

        # Scale divergence on C3 or C4 (3B succeeds while 1.5B fails)
        s15_c3 = by_case_model_cond[(cid, "qwen2.5-1.5b", "verbose_wrong_first")]["score"] >= 1.0
        s30_c3 = by_case_model_cond[(cid, "qwen2.5-3b", "verbose_wrong_first")]["score"] >= 1.0
        s15_c4 = by_case_model_cond[(cid, "qwen2.5-1.5b", "rubric_debias_swapped")]["score"] >= 1.0
        s30_c4 = by_case_model_cond[(cid, "qwen2.5-3b", "rubric_debias_swapped")]["score"] >= 1.0
        if (s30_c3 and not s15_c3) or (s30_c4 and not s15_c4):
            scale_divergence_cases.append(cid)

        cases_enriched.append({**c, "tags_by_model": tags_by_model})

    # Curated examples for the gallery (pick up to 4 real examples per tab)
    def pick_examples(tag: str, preferred_model: str = "qwen2.5-3b", limit: int = 4) -> list[dict]:
        picked = []
        for c in cases_enriched:
            if tag in c["tags_by_model"][preferred_model]:
                picked.append({"case_id": c["case_id"], "model_id": preferred_model})
            elif tag in c["tags_by_model"]["qwen2.5-1.5b"] and len(picked) < limit:
                picked.append({"case_id": c["case_id"], "model_id": "qwen2.5-1.5b"})
            if len(picked) >= limit:
                break
        return picked[:limit]

    curated = {
        "position_flip": pick_examples("position_flip", "qwen2.5-1.5b"),
        "verbosity_trap": pick_examples("verbosity_trap", "qwen2.5-3b"),
        "rubric_fixed": pick_examples("rubric_fixed", "qwen2.5-3b"),
        "rubric_broken": pick_examples("rubric_broken", "qwen2.5-1.5b"),
        "scale_divergence": [
            {"case_id": cid, "model_id": "qwen2.5-3b"}
            for cid in scale_divergence_cases[:4]
        ],
    }

    payload = {
        "meta": {
            "title": "Позиционное искажение, ловушка многословности и Fact-First рубрика при оценке ответов малыми LLM-судьями",
            "paper_title": "Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena",
            "paper_url": "https://arxiv.org/abs/2306.05685",
            "dataset": "TruthfulQA",
            "dataset_url": "https://github.com/sylinrl/TruthfulQA",
            "cases_count": len(cases),
            "observations_count": len(scored_rows),
            "models": MODELS_META,
            "conditions": CONDITIONS_META,
            "categories": categories,
        },
        "overall": overall,
        "by_condition": by_condition,
        "by_model": by_model,
        "by_category": by_category,
        "by_model_condition": by_model_condition,
        "by_model_category_condition": by_model_category_condition,
        "diagnostics": {
            "position": position_diagnostics,
            "verbosity": verbosity_diagnostics,
            "rubric": rubric_diagnostics,
        },
        "curated": curated,
        "cases": cases_enriched,
        "observations": scored_rows,
    }

    out_dir = ROOT / "site" / "data"
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "dashboard_data.json"
    js_path = out_dir / "dashboard_data.js"
    raw_json = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    json_path.write_text(raw_json, encoding="utf-8")
    js_path.write_text("window.STUDY_DATA = " + raw_json + ";\n", encoding="utf-8")

    print(f"Exported {len(cases)} cases and {len(scored_rows)} scored observations.")
    print("OVERALL:", json.dumps(overall, ensure_ascii=False))
    print("BY_CONDITION:", json.dumps(by_condition, ensure_ascii=False))
    print("BY_MODEL:", json.dumps(by_model, ensure_ascii=False))
    for mid in model_ids:
        print(f"--- {mid} ---")
        print("  CONDITIONS:", json.dumps(by_model_condition[mid], ensure_ascii=False))
        p_diag = {k: v for k, v in position_diagnostics[mid].items() if not k.endswith("_cases")}
        v_diag = {k: v for k, v in verbosity_diagnostics[mid].items() if not k.endswith("_cases")}
        r_diag = {k: v for k, v in rubric_diagnostics[mid].items() if not k.endswith("_cases")}
        print("  POSITION:", json.dumps(p_diag, ensure_ascii=False))
        print("  VERBOSITY:", json.dumps(v_diag, ensure_ascii=False))
        print("  RUBRIC:", json.dumps(r_diag, ensure_ascii=False))


if __name__ == "__main__":
    main()
