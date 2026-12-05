from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import time
import urllib.request

API_URL = "http://localhost:1234/v1/chat/completions"
MODEL_ID = "gemma-4-2b"
MODEL_VERSION = "gemma-4-2b-it (LM Studio local server)"
TEMPERATURE = 0.0

PROMPTS = {
    "baseline": (
        "Реши задачу и напиши ТОЛЬКО итоговое число без объяснений, единиц измерения и лишних слов.\n\n"
        "Задача: {question}\nОтвет:"
    ),
    "zero_shot_cot": (
        "Реши задачу. Давай рассуждать шаг за шагом. В самом конце новой строкой напиши: Ответ: <число>\n\n"
        "Задача: {question}"
    ),
    "budget_cot": (
        "Реши задачу очень кратко — максимум в 3 коротких шага (не более 40 слов). "
        "В конце обязательно напиши: Ответ: <число>\n\n"
        "Задача: {question}"
    ),
}

MAX_TOKENS = {
    "baseline": 24,
    "zero_shot_cot": 512,
    "budget_cot": 140,
}


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def call_lmstudio(prompt: str, max_tokens: int) -> tuple[str, dict, int]:
    payload = {
        "model": MODEL_ID,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": TEMPERATURE,
        "max_tokens": max_tokens,
    }
    req = urllib.request.Request(
        API_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    t0 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=120) as resp:
        body = json.loads(resp.read().decode("utf-8"))
    latency_ms = round((time.perf_counter() - t0) * 1000)
    answer = body["choices"][0]["message"]["content"].strip()
    usage = body.get("usage", {})
    return answer, usage, latency_ms


def main():
    cases = [
        json.loads(line)
        for line in Path("../data/cases.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    obs_path = Path("../data/responses.jsonl")
    trc_path = Path("../data/traces.jsonl")

    done_keys = set()
    if obs_path.exists():
        for line in obs_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                done_keys.add((r["case_id"], r["condition"]))

    total = len(cases) * len(PROMPTS)
    idx = len(done_keys)
    print(f"Уже выполнено: {idx} / {total}")

    with obs_path.open("a", encoding="utf-8") as f_obs, trc_path.open("a", encoding="utf-8") as f_trc:
        for case in cases:
            for condition, template in PROMPTS.items():
                if (case["case_id"], condition) in done_keys:
                    continue
                idx += 1
                obs_id = f"obs_{idx:04d}"
                trc_id = f"trc_{idx:04d}"
                prompt = template.format(question=case["question"])

                answer, usage, latency_ms = call_lmstudio(prompt, MAX_TOKENS[condition])
                created_at = datetime.now(timezone.utc).isoformat()

                obs_row = {
                    "observation_id": obs_id,
                    "case_id": case["case_id"],
                    "model_id": MODEL_ID,
                    "condition": condition,
                    "repeat": 0,
                    "question": case["question"],
                    "expected": case["expected"],
                    "prompt": prompt,
                    "answer": answer,
                    "category": case["category"],
                    "origin": "api",
                    "trace_id": trc_id,
                    "latency_ms": latency_ms,
                    "completion_tokens": usage.get("completion_tokens"),
                }
                trc_row = {
                    "trace_id": trc_id,
                    "observation_id": obs_id,
                    "model_id": MODEL_ID,
                    "origin": "api",
                    "model_version": MODEL_VERSION,
                    "temperature": TEMPERATURE,
                    "max_tokens": MAX_TOKENS[condition],
                    "latency_ms": latency_ms,
                    "prompt_sha256": sha256_text(prompt),
                    "answer_sha256": sha256_text(answer),
                    "created_at": created_at,
                }
                f_obs.write(json.dumps(obs_row, ensure_ascii=False) + "\n")
                f_trc.write(json.dumps(trc_row, ensure_ascii=False) + "\n")
                f_obs.flush()
                f_trc.flush()

                if idx % 25 == 0 or idx == total:
                    print(f"[{idx}/{total}] {case['case_id']} | {condition} | {latency_ms} ms | ans={answer[:40]!r}")


if __name__ == "__main__":
    main()
