import hashlib
import json
import math
import os
import random
import re
import time
import urllib.request
from collections import Counter
from datetime import datetime, timezone

LM_STUDIO_BASE = "http://localhost:1234/v1"
SQUAD_DEV_URL = "https://rajpurkar.github.io/SQuAD-explorer/dataset/dev-v1.1.json"
MODEL_ID = "gemma-4-e2b"
MODEL_VERSION = "unsloth/gemma-4-E2B-it-qat-GGUF"
NUM_QUESTIONS = 250  # 250 вопросов * 4 условия = 1000 ответов
SEED = 42

os.makedirs("data", exist_ok=True)
CASES_PATH = "../data/cases.jsonl"
RESPONSES_PATH = "../data/responses.jsonl"
TRACES_PATH = "../data/traces.jsonl"
RAW_SQUAD_PATH = "../data/squad_dev_v1.1.json"


def sha256_str(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def tokenize(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())


def detect_lm_studio_model() -> str:
    """Получает фактический идентификатор модели с локального сервера LM Studio."""
    try:
        req = urllib.request.Request(f"{LM_STUDIO_BASE}/models", method="GET")
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        models = data.get("data", [])
        if models:
            detected = models[0]["id"]
            print(f"Подключено к LM Studio. Активная модель: {detected}")
            return detected
    except Exception as exc:
        raise RuntimeError(
            f"Не удалось подключиться к LM Studio по адресу {LM_STUDIO_BASE}. "
            f"Убедитесь, что вкладка Local Server запущена (порт 1234). Детали: {exc}"
        )
    return MODEL_VERSION


class SimpleBM25:
    """Классический BM25 на стандартной библиотеке Python."""

    def __init__(self, corpus_tokens: list[list[str]], k1: float = 1.5, b: float = 0.75):
        self.k1 = k1
        self.b = b
        self.doc_freqs = []
        self.doc_lens = []
        df = Counter()
        for tokens in corpus_tokens:
            self.doc_lens.append(len(tokens))
            freqs = Counter(tokens)
            self.doc_freqs.append(freqs)
            for term in freqs:
                df[term] += 1
        self.n_docs = len(corpus_tokens)
        self.avgdl = sum(self.doc_lens) / max(self.n_docs, 1)
        self.idf = {
            term: math.log((self.n_docs - freq + 0.5) / (freq + 0.5) + 1.0)
            for term, freq in df.items()
        }

    def get_scores(self, query_tokens: list[str]) -> list[float]:
        scores = [0.0] * self.n_docs
        for term in query_tokens:
            if term not in self.idf:
                continue
            idf = self.idf[term]
            for i, freqs in enumerate(self.doc_freqs):
                tf = freqs.get(term, 0)
                if tf:
                    denom = tf + self.k1 * (1.0 - self.b + self.b * self.doc_lens[i] / self.avgdl)
                    scores[i] += idf * (tf * (self.k1 + 1.0)) / denom
        return scores


def prepare_dataset_and_retriever():
    if not os.path.exists(RAW_SQUAD_PATH):
        print("Скачивание SQuAD v1.1 (около 5 МБ)...")
        urllib.request.urlretrieve(SQUAD_DEV_URL, RAW_SQUAD_PATH)

    with open(RAW_SQUAD_PATH, "r", encoding="utf-8") as f:
        raw = json.load(f)

    rows = []
    for article in raw["data"]:
        title = article["title"]
        for para in article["paragraphs"]:
            context = para["context"]
            for qa in para["qas"]:
                answers = list(dict.fromkeys(a["text"] for a in qa["answers"]))
                rows.append({
                    "title": title,
                    "context": context,
                    "question": qa["question"],
                    "answers": answers,
                })

    unique_contexts = list(dict.fromkeys(r["context"] for r in rows))
    ctx_to_id = {ctx: f"doc_{i:04d}" for i, ctx in enumerate(unique_contexts)}

    rng = random.Random(SEED)
    rng.shuffle(rows)

    selected_cases = []
    seen_contexts = set()
    for row in rows:
        if row["context"] in seen_contexts:
            continue
        seen_contexts.add(row["context"])
        selected_cases.append({
            "case_id": f"q{len(selected_cases)+1:03d}",
            "question": row["question"].strip(),
            "expected": row["answers"][0].strip(),
            "expected_aliases": row["answers"],
            "category": row["title"],
            "gold_doc_id": ctx_to_id[row["context"]],
        })
        if len(selected_cases) >= NUM_QUESTIONS:
            break

    with open(CASES_PATH, "w", encoding="utf-8") as f:
        for c in selected_cases:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")

    print(f"Индексация {len(unique_contexts)} уникальных документов в BM25...")
    bm25 = SimpleBM25([tokenize(doc) for doc in unique_contexts])
    return selected_cases, unique_contexts, bm25


def build_prompt(condition: str, question: str, docs: list[dict]) -> tuple[str, str]:
    if condition == "no_rag":
        sys_msg = (
            "You are a concise factual QA assistant. Answer the question directly "
            "using only a short phrase or entity. Do not write full explanations."
        )
        return sys_msg, f"Question: {question}\nShort Answer:"

    context_block = "\n\n".join(
        f"[Doc {i+1} | {d['doc_id']}]: {d['text']}" for i, d in enumerate(docs)
    )
    if condition in ("rag_top1", "rag_top5"):
        sys_msg = (
            "You are a factual QA assistant. Answer the question using the provided "
            "context documents. Reply with only the short exact answer."
        )
        return sys_msg, f"Context:\n{context_block}\n\nQuestion: {question}\nShort Answer:"

    if condition == "rag_top5_grounded":
        sys_msg = (
            "You are a strict extractive QA assistant. Carefully find the single document that actually contains the answer "
            "and ignore distracting documents. If none of the documents contain the answer, reply 'UNKNOWN'. "
            "Output ONLY the short exact answer phrase without extra words."
        )
        return sys_msg, f"Documents:\n{context_block}\n\nQuestion: {question}\nExact Short Answer:"

    raise ValueError(f"Unknown condition: {condition}")


def call_lm_studio(api_model_name: str, sys_msg: str, user_msg: str) -> tuple[str, dict]:
    payload = json.dumps({
        "model": api_model_name,
        "messages": [
            {"role": "system", "content": sys_msg},
            {"role": "user", "content": user_msg},
        ],
        "temperature": 0.0,
        "max_tokens": 64,
    }).encode("utf-8")

    req = urllib.request.Request(
        f"{LM_STUDIO_BASE}/chat/completions",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    answer = (data["choices"][0]["message"]["content"] or "").strip()
    return answer, data.get("usage", {})


def main():
    api_model_name = detect_lm_studio_model()
    cases, corpus, bm25 = prepare_dataset_and_retriever()

    done_keys = set()
    existing_count = 0
    if os.path.exists(RESPONSES_PATH):
        with open(RESPONSES_PATH, "r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    rec = json.loads(line)
                    done_keys.add((rec["case_id"], rec["condition"]))
                    existing_count += 1

    conditions = ["no_rag", "rag_top1", "rag_top5", "rag_top5_grounded"]
    tasks = []
    for case in cases:
        scores = bm25.get_scores(tokenize(case["question"]))
        top5_indices = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)[:5]
        top5_docs = [
            {"doc_id": f"doc_{idx:04d}", "text": corpus[idx], "bm25_score": round(float(scores[idx]), 4)}
            for idx in top5_indices
        ]
        for cond in conditions:
            if (case["case_id"], cond) not in done_keys:
                tasks.append((case, cond, top5_docs))

    total = len(tasks)
    print(f"Уже собрано: {existing_count}. Осталось выполнить: {total} запросов.")
    if not tasks:
        print("Все 1000 наблюдений уже собраны!")
        return

    obs_counter = existing_count
    start_batch = time.perf_counter()
    with open(RESPONSES_PATH, "a", encoding="utf-8") as resp_f, open(TRACES_PATH, "a", encoding="utf-8") as trace_f:
        for idx, (case, cond, top5_docs) in enumerate(tasks, 1):
            used_docs = [] if cond == "no_rag" else (top5_docs[:1] if cond == "rag_top1" else top5_docs[:5])
            retrieved_ids = [d["doc_id"] for d in used_docs]
            has_gold = case["gold_doc_id"] in retrieved_ids
            gold_rank = (retrieved_ids.index(case["gold_doc_id"]) + 1) if has_gold else None

            sys_msg, user_msg = build_prompt(cond, case["question"], used_docs)
            full_prompt_text = f"[SYSTEM]\n{sys_msg}\n\n[USER]\n{user_msg}"

            t0 = time.perf_counter()
            answer_text, usage = call_lm_studio(api_model_name, sys_msg, user_msg)
            latency_ms = round((time.perf_counter() - t0) * 1000, 1)

            obs_counter += 1
            obs_id = f"o{obs_counter:04d}"
            trace_id = f"t{obs_counter:04d}"

            resp_f.write(json.dumps({
                "observation_id": obs_id,
                "case_id": case["case_id"],
                "model_id": MODEL_ID,
                "condition": cond,
                "repeat": 0,
                "question": case["question"],
                "expected": case["expected"],
                "expected_aliases": case["expected_aliases"],
                "prompt": full_prompt_text,
                "answer": answer_text,
                "category": case["category"],
                "origin": "api",
                "trace_id": trace_id,
                "has_gold_doc": has_gold,
                "gold_rank": gold_rank,
                "retrieved_doc_ids": retrieved_ids,
            }, ensure_ascii=False) + "\n")

            trace_f.write(json.dumps({
                "trace_id": trace_id,
                "observation_id": obs_id,
                "model_id": MODEL_ID,
                "origin": "api",
                "model_version": MODEL_VERSION,
                "api_model_name": api_model_name,
                "temperature": 0.0,
                "max_tokens": 64,
                "latency_ms": latency_ms,
                "prompt_tokens": usage.get("prompt_tokens"),
                "completion_tokens": usage.get("completion_tokens"),
                "retrieved_doc_ids": retrieved_ids,
                "has_gold_doc": has_gold,
                "gold_rank": gold_rank,
                "prompt_sha256": sha256_str(full_prompt_text),
                "answer_sha256": sha256_str(answer_text),
                "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            }, ensure_ascii=False) + "\n")

            resp_f.flush()
            trace_f.flush()

            if idx % 10 == 0 or idx == total:
                elapsed = time.perf_counter() - start_batch
                eta = (elapsed / idx) * (total - idx)
                print(f"[{idx}/{total}] Прошло: {elapsed:.0f}с | Осталось: ~{eta:.0f}с | Ответ: {answer_text[:40]!r}")


if __name__ == "__main__":
    main()
