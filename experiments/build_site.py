import json
import os
import sys
from collections import defaultdict

sys.path.insert(0, os.getcwd())
from experiments.evaluate import score

os.makedirs("site", exist_ok=True)


def load_jsonl(path: str) -> list[dict]:
    with open(path, "r", encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def main():
    responses = load_jsonl("data/responses.jsonl")
    traces = {t["trace_id"]: t for t in load_jsonl("data/traces.jsonl")}

    cond_order = ["no_rag", "rag_top1", "rag_top5", "rag_top5_grounded"]
    cond_labels = {
        "no_rag": "Без контекста (top_k=0)",
        "rag_top1": "Базовый RAG (top_k=1)",
        "rag_top5": "Расширенный RAG (top_k=5)",
        "rag_top5_grounded": "Эксперимент: top_k=5 + фильтр",
    }

    stats = defaultdict(lambda: {
        "count": 0, "f1_sum": 0.0, "em_count": 0, "gold_hits": 0,
        "latency_sum": 0.0, "err_retrieval": 0, "err_generation": 0
    })

    by_case = defaultdict(dict)
    for r in responses:
        sc = score(r)["score"]
        c = r["condition"]
        tr = traces.get(r["trace_id"], {})
        lat = float(tr.get("latency_ms") or 0.0)
        has_gold = bool(r.get("has_gold_doc"))

        s = stats[c]
        s["count"] += 1
        s["f1_sum"] += sc
        if sc >= 0.8:
            s["em_count"] += 1
        if has_gold:
            s["gold_hits"] += 1
        s["latency_sum"] += lat

        if sc < 0.5:
            if c != "no_rag" and not has_gold:
                s["err_retrieval"] += 1
            else:
                s["err_generation"] += 1

        by_case[r["case_id"]][c] = {
            "question": r["question"],
            "expected": r["expected"],
            "category": r["category"],
            "answer": r.get("answer", ""),
            "score": sc,
            "has_gold": has_gold,
            "gold_rank": r.get("gold_rank"),
            "latency_ms": round(lat),
        }

    summary = []
    for c in cond_order:
        s = stats[c]
        n = max(s["count"], 1)
        summary.append({
            "id": c,
            "label": cond_labels[c],
            "count": s["count"],
            "avg_f1": round(s["f1_sum"] / n * 100, 1),
            "acc_pct": round(s["em_count"] / n * 100, 1),
            "recall_pct": round(s["gold_hits"] / n * 100, 1),
            "avg_latency": round(s["latency_sum"] / n),
            "err_retrieval": s["err_retrieval"],
            "err_generation": s["err_generation"],
        })

    sample_cases = [
        {
            "case_id": cid,
            "category": by_case[cid]["no_rag"]["category"],
            "question": by_case[cid]["no_rag"]["question"],
            "expected": by_case[cid]["no_rag"]["expected"],
            "runs": by_case[cid],
        }
        for cid in sorted(by_case.keys())[:80]
    ]

    with open("experiments/template.html", "r", encoding="utf-8") as f:
        tpl = f.read()

    payload = json.dumps({"summary": summary, "cases": sample_cases}, ensure_ascii=False)
    with open("site/index.html", "w", encoding="utf-8") as f:
        f.write(tpl.replace("__DATA_JSON__", payload))

    print("Готово! Сайт записан в site/index.html")
    for s in summary:
        print(f"{s['id']:18s} | F1={s['avg_f1']:5.1f}% | Exact={s['acc_pct']:5.1f}% | Recall={s['recall_pct']:5.1f}%")


if __name__ == "__main__":
    main()
