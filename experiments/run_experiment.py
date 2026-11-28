"""Реальные запросы Ollama, с возобновлением и фиксацией происхождения."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
import random
import time
from urllib.request import Request, urlopen
from urllib.error import URLError
from experiments.design import (ROOT, MODEL, MODEL_ID, OPTIONS, CONDITIONS, SEED,
                                make_cases, make_prompt, read_jsonl, write_jsonl)


def request(base, endpoint, payload=None, timeout=600):
    data = None if payload is None else json.dumps(payload).encode('utf-8')
    req = Request(base.rstrip('/') + endpoint, data=data, headers={'Content-Type': 'application/json'})
    with urlopen(req, timeout=timeout) as response:
        return json.load(response)


def sha(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def append(path, row):
    with path.open('a', encoding='utf-8', newline='\n') as f:
        f.write(json.dumps(row, ensure_ascii=False) + '\n')
        f.flush()
        os.fsync(f.fileno())


def run(root, base, limit, timeout):
    data = root / 'data'
    cases = read_jsonl(data / 'cases.jsonl')
    if cases != list(make_cases()):
        raise ValueError('Набор не соответствует протоколу. Сначала запусти generate_cases.')
    tags = request(base, '/api/tags', timeout=timeout)['models']
    model = next((m for m in tags if m.get('name') == MODEL or m.get('model') == MODEL), None)
    if not model or not model.get('digest'):
        raise ValueError(f'В Ollama не найдена модель {MODEL} с digest. Проверь ollama list.')
    digest = model['digest']
    version = request(base, '/api/version', timeout=timeout).get('version', 'unknown')
    rp, tp = data / 'responses.jsonl', data / 'traces.jsonl'
    observations, traces = read_jsonl(rp), read_jsonl(tp)
    trace_by_id = {t['trace_id']: t for t in traces}
    if len(trace_by_id) != len(traces):
        raise ValueError('Обнаружены дубликаты трасс.')
    by_case = {c['case_id']: c for c in cases}
    done = set()
    used = set()
    for row in observations:
        t = trace_by_id.get(row['trace_id'])
        key = (row['case_id'], row['condition'])
        case = by_case[row['case_id']]
        if (key in done or not t or t['observation_id'] != row['observation_id']
                or t['model_digest'] != digest or t['options'] != OPTIONS
                or row['model_id'] != MODEL_ID or row['repeat'] != 0
                or row['prompt'] != make_prompt(case, row['condition'])
                or row['question'] != case['question'] or row['expected'] != case['expected']
                or t['prompt_sha256'] != sha(row['prompt']) or t['answer_sha256'] != sha(row['answer'])):
            raise ValueError('Сохранённые данные/модель/параметры отличаются. Не смешиваем эксперименты.')
        done.add(key)
        used.add(row['trace_id'])
    # При остановке между двумя записями остаётся только один лишний трейс.
    if len(used) != len(traces):
        print('Удаляем трассы без завершённого наблюдения; эти задания будут запрошены заново.')
        write_jsonl(tp, [t for t in traces if t['trace_id'] in used])
    selected = cases[:limit]
    total = len(selected) * len(CONDITIONS)
    completed = sum((c['case_id'], cond) in done for c in selected for cond in CONDITIONS)
    print(f'Модель: {MODEL}; digest: {digest}; Ollama: {version}', flush=True)
    print(f'Готово в выбранной выборке: {completed}/{total}', flush=True)
    for case in selected:
        order = list(CONDITIONS)
        random.Random(SEED + int(case['case_id'][1:])).shuffle(order)
        for cond in order:
            key = (case['case_id'], cond)
            if key in done:
                continue
            prompt = make_prompt(case, cond)
            started = datetime.now(timezone.utc).isoformat()
            before = time.monotonic()
            result = request(base, '/api/generate', {'model': MODEL, 'prompt': prompt,
                             'stream': False, 'options': OPTIONS, 'keep_alive': '10m'}, timeout)
            answer = result.get('response')
            if result.get('done') is not True or not isinstance(answer, str):
                raise ValueError('Ollama не вернул завершённый ответ. Запись не сохранена.')
            prompt_tokens = result.get('prompt_eval_count')
            if prompt_tokens is not None and prompt_tokens + OPTIONS['num_predict'] >= OPTIONS['num_ctx']:
                raise ValueError('Контекст близок к лимиту; проверь усечение и протокол до продолжения.')
            obs_id = f'o-{case["case_id"]}-{cond}'
            trace_id = f't-{case["case_id"]}-{cond}'
            obs = {'observation_id': obs_id, 'case_id': case['case_id'], 'model_id': MODEL_ID,
                   'condition': cond, 'repeat': 0, 'question': case['question'], 'expected': case['expected'],
                   'prompt': prompt, 'answer': answer, 'category': case['category'], 'origin': 'ollama', 'trace_id': trace_id}
            trace = {'trace_id': trace_id, 'observation_id': obs_id, 'model_id': MODEL_ID,
                     'origin': 'ollama', 'model_version': MODEL, 'model_digest': digest, 'ollama_version': version,
                     'temperature': OPTIONS['temperature'], 'seed': OPTIONS['seed'], 'options': dict(OPTIONS),
                     'created_at': started, 'latency_ms': round((time.monotonic()-before)*1000),
                     'prompt_sha256': sha(prompt), 'answer_sha256': sha(answer),
                     **{k: result[k] for k in ('done_reason','prompt_eval_count','eval_count','total_duration','load_duration','prompt_eval_duration','eval_duration') if k in result}}
            append(tp, trace)
            append(rp, obs)
            done.add(key)
            completed += 1
            print(f'[{completed}/{total}] {case["case_id"]} {cond}: {answer!r}', flush=True)
    print('Запуск завершён. Данные сохранены в data/.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--url', default='http://127.0.0.1:11434')
    parser.add_argument('--limit-cases', type=int, default=200)
    parser.add_argument('--timeout', type=int, default=600)
    args = parser.parse_args()
    if not 1 <= args.limit_cases <= 200 or args.timeout <= 0:
        parser.error('limit-cases: 1–200; timeout > 0')
    # Исключаем два параллельных запуска в одном каталоге.
    lock = ROOT / 'build/run.lock'
    lock.parent.mkdir(exist_ok=True)
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        raise SystemExit('Есть build/run.lock. Если другой процесс точно завершён, удали этот файл вручную.')
    try:
        os.close(fd)
        run(ROOT, args.url, args.limit_cases, args.timeout)
    except KeyboardInterrupt:
        print('\nОстановлено пользователем. Повторный запуск продолжит сохранённые задания.')
        raise SystemExit(130)
    except (URLError, OSError, ValueError, KeyError) as exc:
        raise SystemExit(f'Ошибка: {exc}. Сохранённые наблюдения остаются в data/.') from exc
    finally:
        lock.unlink(missing_ok=True)


if __name__ == '__main__':
    main()
