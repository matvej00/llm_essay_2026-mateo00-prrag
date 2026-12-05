from collections import defaultdict
import json
from pathlib import Path
import sys
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.evaluate import score


def main():
    study = yaml.safe_load((ROOT / "study.yml").read_text(encoding="utf-8"))
    responses_rel = study.get("data", {}).get("observations", "data/responses.jsonl")
    responses_path = ROOT / responses_rel

    if not responses_path.is_file():
        # Ищем файл в проекте, если он лежит в другой подпапке
        found = list(ROOT.rglob("responses.jsonl"))
        if not found:
            raise FileNotFoundError(f"Файл responses.jsonl не найден ни в {responses_path}, ни в подпапках {ROOT}")
        responses_path = found[0]
        print(f"Найден файл данных: {responses_path}")

    rows = [
        json.loads(line)
        for line in responses_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]

    scored_rows = []
    for r in rows:
        res = score(r)
        scored_rows.append({**r, "score": res["score"], "reason": res["reason"]})

    conditions = ["baseline", "zero_shot_cot", "budget_cot"]
    categories = ["one_step", "multi_step", "logic_trap"]

    overall = {}
    for cond in conditions:
        subset = [r for r in scored_rows if r["condition"] == cond]
        n = len(subset)
        correct = sum(1 for r in subset if r["score"] >= 1.0)
        avg_lat = round(sum(r.get("latency_ms", 0) for r in subset) / max(1, n))
        avg_tok = round(sum(r.get("completion_tokens", 0) or 0 for r in subset) / max(1, n), 1)
        overall[cond] = {
            "n": n,
            "correct": correct,
            "errors": n - correct,
            "accuracy": round(correct / max(1, n) * 100, 2),
            "avg_latency_ms": avg_lat,
            "avg_tokens": avg_tok,
        }

    by_category = {}
    for cat in categories:
        by_category[cat] = {}
        for cond in conditions:
            subset = [r for r in scored_rows if r["category"] == cat and r["condition"] == cond]
            n = len(subset)
            correct = sum(1 for r in subset if r["score"] >= 1.0)
            avg_lat = round(sum(r.get("latency_ms", 0) for r in subset) / max(1, n))
            by_category[cat][cond] = {
                "n": n,
                "correct": correct,
                "accuracy": round(correct / max(1, n) * 100, 2),
                "avg_latency_ms": avg_lat,
            }

    by_case = defaultdict(dict)
    for r in scored_rows:
        by_case[r["case_id"]][r["condition"]] = r

    selected_cases = []
    buckets = {"budget_win": 0, "cot_win": 0, "all_fail": 0, "all_ok": 0}
    limits = {"budget_win": 8, "cot_win": 5, "all_fail": 8, "all_ok": 4}

    for cid in sorted(by_case.keys()):
        item = by_case[cid]
        if len(item) < 3:
            continue
        b_ok = item["baseline"]["score"] >= 1.0
        z_ok = item["zero_shot_cot"]["score"] >= 1.0
        e_ok = item["budget_cot"]["score"] >= 1.0

        if not b_ok and not z_ok and e_ok:
            tag = "budget_win"
        elif not b_ok and z_ok and not e_ok:
            tag = "cot_win"
        elif not b_ok and not z_ok and not e_ok:
            tag = "all_fail"
        elif b_ok and z_ok and e_ok:
            tag = "all_ok"
        else:
            continue

        if buckets[tag] >= limits[tag]:
            continue
        buckets[tag] += 1

        sample = item["baseline"]
        selected_cases.append({
            "case_id": cid,
            "tag": tag,
            "category": sample["category"],
            "question": sample["question"],
            "expected": sample["expected"],
            "responses": {
                cond: {
                    "answer": item[cond]["answer"],
                    "score": item[cond]["score"],
                    "reason": item[cond]["reason"],
                    "latency_ms": item[cond].get("latency_ms", 0),
                    "tokens": item[cond].get("completion_tokens", 0),
                }
                for cond in conditions
            },
        })

    out = {
        "model_id": scored_rows[0]["model_id"] if scored_rows else "gemma-4-2b",
        "total_observations": len(scored_rows),
        "total_cases": len(by_case),
        "overall": overall,
        "by_category": by_category,
        "cases": selected_cases,
    }

    site_dir = ROOT / "site"
    site_dir.mkdir(exist_ok=True)
    out_path = site_dir / "data.json"
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Успешно сгенерирован {out_path} ({len(selected_cases)} кейсов для инспектора)")


if __name__ == "__main__":
    main()
