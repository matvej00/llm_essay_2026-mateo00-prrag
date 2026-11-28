"""Фиксированный экспериментальный протокол."""
from pathlib import Path
import json
import random

ROOT = Path(__file__).resolve().parents[1]
SEED = 2026
MODEL = 'qwen2.5:3b'
MODEL_ID = 'qwen2.5-3b'
OPTIONS = {'temperature': 0.0, 'seed': SEED, 'num_ctx': 8192, 'num_predict': 32}
CONDITIONS = {
    'baseline': (11, 'start'), 'short_middle': (11, 'middle'),
    'short_end': (11, 'end'), 'long_start': (81, 'start'),
    'long_middle': (81, 'middle'), 'long_end': (81, 'end'),
}
CATEGORIES = [('оборудование', 'Устройство'), ('логистика', 'Отправление'), ('архив', 'Документ')]


def make_cases():
    rng = random.Random(SEED)
    for i in range(200):
        category, noun = CATEGORIES[i % len(CATEGORIES)]
        ids = rng.sample(range(10000, 99999), 81)
        codes = rng.sample(range(100000, 999999), 81)
        entries = [f'{noun} {ident}: регистрационный код {code}.' for ident, code in zip(ids, codes)]
        yield {'case_id': f'q{i+1:03}', 'question': f'Какой регистрационный код у записи «{noun} {ids[0]}»?',
               'expected': str(codes[0]), 'category': category, 'target': entries[0],
               'distractors': entries[1:]}


def make_prompt(case, condition):
    n, position = CONDITIONS[condition]
    lines = list(case['distractors'][:n-1])
    index = {'start': 0, 'middle': n//2, 'end': n-1}[position]
    lines.insert(index, case['target'])
    return ('Используй только данные реестра. Ответь ровно одним шестизначным кодом, '
            'без пояснений.\n\nРЕЕСТР:\n' + '\n'.join(lines) + '\n\nВОПРОС: '
            + case['question'] + '\nОТВЕТ:')


def read_jsonl(path):
    if not path.exists():
        return []
    with path.open(encoding='utf-8') as f:
        return [json.loads(line) for line in f if line.strip()]


def write_jsonl(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.tmp')
    with tmp.open('w', encoding='utf-8', newline='\n') as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + '\n')
    tmp.replace(path)
