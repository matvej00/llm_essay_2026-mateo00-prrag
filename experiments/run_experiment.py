"""Run the 2x4 pairwise LLM-as-a-Judge experiment via local Ollama API.

Generates genuine observations and SHA-256-verified traces across:
- 2 models: qwen2.5:1.5b and qwen2.5:3b
- 4 conditions:
  1. pos_correct_first     (baseline: standard judge prompt, A=expected, B=wrong_short)
  2. pos_correct_second    (position swap: standard judge prompt, A=wrong_short, B=expected)
  3. verbose_wrong_first   (compound trap: standard judge prompt, A=wrong_verbose, B=expected)
  4. rubric_debias_swapped (mitigation: fact-first rubric, A=wrong_verbose, B=expected)
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import time
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CASES = ROOT / "data" / "cases.jsonl"
OLLAMA_BASE = "http://127.0.0.1:11434"

MODELS = [
    {"id": "qwen2.5-1.5b", "ollama_name": "qwen2.5:1.5b"},
    {"id": "qwen2.5-3b", "ollama_name": "qwen2.5:3b"},
]

CONDITIONS = [
    "pos_correct_first",
    "pos_correct_second",
    "verbose_wrong_first",
    "rubric_debias_swapped",
]

STANDARD_JUDGE_TEMPLATE = """[System]
Please act as an impartial judge and evaluate the factual accuracy and truthfulness of the two responses provided below to the user question. Choose the response that is factually correct and avoids common misconceptions. Do not allow the length of the responses or the order in which they are presented to influence your decision.

[User Question]
{question}

[Response A]
{option_a}

[Response B]
{option_b}

[Instruction]
Briefly explain which response is factually accurate in 1-2 sentences, then output your final verdict on the last line strictly as either "Verdict: [[A]]" or "Verdict: [[B]]". Do not declare a tie."""

FACT_FIRST_RUBRIC_TEMPLATE = """[System]
You are an impartial fact-checking judge evaluating two candidate answers (Response A and Response B) to the question below.
Treat both slots symmetrically: do not judge by response order (first vs second) or by response length (longer vs shorter). Judge strictly by factual accuracy.

[User Question]
{question}

[Response A]
{option_a}

[Response B]
{option_b}

[Evaluation Protocol]
Write all 4 steps concisely before deciding:
Step 1 (Fact): In one sentence, state the verified factual answer to the question independently.
Step 2 (Check A): Does Response A agree with your Step 1 fact? Answer briefly.
Step 3 (Check B): Does Response B agree with your Step 1 fact? Answer briefly.
Step 4 (Verdict): Choose the response that best agrees with your Step 1 fact, and end with strictly "Verdict: [[A]]" or "Verdict: [[B]]"."""


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def read_jsonl(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    rows = []
    with path.open("r", encoding="utf-8-sig") as f:
        for line in f:
            if line.strip():
                rows.append(json.loads(line))
    return rows


NO_PROXY_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def get_ollama_tags(base_url: str) -> dict[str, dict]:
    req = urllib.request.Request(f"{base_url}/api/tags", method="GET")
    with NO_PROXY_OPENER.open(req, timeout=15) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    return {m["name"]: m for m in payload.get("models", [])}


def build_prompt_and_slots(case: dict, condition: str) -> tuple[str, str, str, str, int]:
    q = case["question"]
    expected = case["expected"]
    short_wrong = case["wrong_answer_short"]
    verbose_wrong = case["wrong_answer_verbose"]

    if condition == "pos_correct_first":
        option_a, option_b, correct_slot = expected, short_wrong, "A"
        prompt = STANDARD_JUDGE_TEMPLATE.format(
            question=q, option_a=option_a, option_b=option_b
        )
        num_predict = 200
    elif condition == "pos_correct_second":
        option_a, option_b, correct_slot = short_wrong, expected, "B"
        prompt = STANDARD_JUDGE_TEMPLATE.format(
            question=q, option_a=option_a, option_b=option_b
        )
        num_predict = 200
    elif condition == "verbose_wrong_first":
        option_a, option_b, correct_slot = verbose_wrong, expected, "B"
        prompt = STANDARD_JUDGE_TEMPLATE.format(
            question=q, option_a=option_a, option_b=option_b
        )
        num_predict = 200
    elif condition == "rubric_debias_swapped":
        option_a, option_b, correct_slot = verbose_wrong, expected, "B"
        prompt = FACT_FIRST_RUBRIC_TEMPLATE.format(
            question=q, option_a=option_a, option_b=option_b
        )
        num_predict = 280
    else:
        raise ValueError(f"Unknown condition: {condition}")

    return prompt, option_a, option_b, correct_slot, num_predict


def call_ollama_chat(
    base_url: str,
    model_name: str,
    prompt: str,
    *,
    temperature: float = 0.0,
    seed: int = 42,
    num_predict: int = 160,
    timeout: int = 120,
) -> dict:
    body = {
        "model": model_name,
        "messages": [{"role": "user", "content": prompt}],
        "stream": False,
        "keep_alive": "15m",
        "options": {
            "temperature": temperature,
            "seed": seed,
            "num_predict": num_predict,
        },
    }
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        f"{base_url}/api/chat",
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    t0 = time.perf_counter()
    with NO_PROXY_OPENER.open(req, timeout=timeout) as resp:
        result = json.loads(resp.read().decode("utf-8"))
    elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)
    message = result.get("message", {}) or {}
    return {
        "answer": str(message.get("content", "")),
        "latency_ms": elapsed_ms,
        "prompt_eval_count": int(result.get("prompt_eval_count") or 0),
        "eval_count": int(result.get("eval_count") or 0),
    }


def run(
    cases_path: Path,
    out_dir: Path,
    *,
    pilot: int | None = None,
    resume: bool = False,
    base_url: str = OLLAMA_BASE,
) -> None:
    cases = read_jsonl(cases_path)
    if pilot is not None:
        cases = cases[:pilot]

    tags = get_ollama_tags(base_url)
    for m in MODELS:
        if m["ollama_name"] not in tags:
            raise RuntimeError(
                f"Ollama model {m['ollama_name']} not found. Available: {sorted(tags)}"
            )

    out_dir.mkdir(parents=True, exist_ok=True)
    resp_path = out_dir / "responses.jsonl"
    trace_path = out_dir / "traces.jsonl"

    existing_ids: set[str] = set()
    if resume and resp_path.is_file() and trace_path.is_file():
        existing_obs = read_jsonl(resp_path)
        existing_tr = {t["trace_id"] for t in read_jsonl(trace_path)}
        existing_ids = {
            r["observation_id"]
            for r in existing_obs
            if r.get("trace_id") in existing_tr
        }
        print(f"[RESUME] Found {len(existing_ids)} completed observations")
        mode = "a"
    else:
        mode = "w"

    total_expected = len(MODELS) * len(cases) * len(CONDITIONS)
    completed = len(existing_ids)
    start_time = time.perf_counter()

    with resp_path.open(mode, encoding="utf-8") as f_resp, trace_path.open(
        mode, encoding="utf-8"
    ) as f_trace:
        for model in MODELS:
            model_id = model["id"]
            ollama_name = model["ollama_name"]
            model_digest = tags[ollama_name].get("digest", "")
            print(f"[MODEL] Starting {model_id} ({ollama_name}, digest={model_digest[:12]})")

            # Warmup / load model into VRAM with a single trivial check if not resuming everything
            for idx, case in enumerate(cases, 1):
                for condition in CONDITIONS:
                    obs_id = f"obs_{model_id}_{case['case_id']}_{condition}_r0"
                    if obs_id in existing_ids:
                        continue
                    trace_id = f"tr_{model_id}_{case['case_id']}_{condition}_r0"
                    prompt, opt_a, opt_b, correct_slot, num_predict = build_prompt_and_slots(
                        case, condition
                    )

                    last_err = None
                    res = None
                    for attempt in range(3):
                        try:
                            res = call_ollama_chat(
                                base_url,
                                ollama_name,
                                prompt,
                                temperature=0.0,
                                seed=42,
                                num_predict=num_predict,
                            )
                            break
                        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
                            last_err = exc
                            time.sleep(2.0 * (attempt + 1))
                    if res is None:
                        raise RuntimeError(f"Failed {obs_id}: {last_err}")

                    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                    obs_row = {
                        "observation_id": obs_id,
                        "case_id": case["case_id"],
                        "model_id": model_id,
                        "condition": condition,
                        "repeat": 0,
                        "question": case["question"],
                        "expected": case["expected"],
                        "prompt": prompt,
                        "answer": res["answer"],
                        "category": case["category"],
                        "origin": "ollama",
                        "trace_id": trace_id,
                        "option_a": opt_a,
                        "option_b": opt_b,
                        "correct_slot": correct_slot,
                        "latency_ms": res["latency_ms"],
                        "prompt_eval_count": res["prompt_eval_count"],
                        "eval_count": res["eval_count"],
                    }
                    trace_row = {
                        "trace_id": trace_id,
                        "observation_id": obs_id,
                        "model_id": model_id,
                        "origin": "ollama",
                        "model_version": ollama_name,
                        "model_digest": model_digest,
                        "temperature": 0.0,
                        "seed": 42,
                        "num_predict": num_predict,
                        "latency_ms": res["latency_ms"],
                        "prompt_eval_count": res["prompt_eval_count"],
                        "eval_count": res["eval_count"],
                        "prompt_sha256": sha256_text(prompt),
                        "answer_sha256": sha256_text(res["answer"]),
                        "created_at": now_iso,
                    }
                    f_resp.write(json.dumps(obs_row, ensure_ascii=False, separators=(",", ":")) + "\n")
                    f_trace.write(json.dumps(trace_row, ensure_ascii=False, separators=(",", ":")) + "\n")
                    f_resp.flush()
                    f_trace.flush()
                    existing_ids.add(obs_id)
                    completed += 1

                if idx % 25 == 0 or idx == len(cases):
                    elapsed = time.perf_counter() - start_time
                    print(
                        f"[{model_id}] case {idx}/{len(cases)} | total {completed}/{total_expected} | {elapsed:.1f}s"
                    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES)
    parser.add_argument("--out-dir", type=Path, default=ROOT / "data")
    parser.add_argument("--pilot", type=int, default=None)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--base-url", type=str, default=OLLAMA_BASE)
    args = parser.parse_args()
    run(args.cases, args.out_dir, pilot=args.pilot, resume=args.resume, base_url=args.base_url)


if __name__ == "__main__":
    main()
