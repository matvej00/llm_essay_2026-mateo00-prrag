"""Сборка данных для сайта из настоящих сохранённых наблюдений."""
from collections import Counter, defaultdict
import json
import random
from experiments.design import ROOT, CONDITIONS, read_jsonl
from experiments.evaluate import score, classify

LABELS = dict(zip(CONDITIONS, ['Короткий — начало', 'Короткий — середина', 'Короткий — конец',
                              'Длинный — начало', 'Длинный — середина', 'Длинный — конец']))


def paired(values):
    if not values:
        return None
    rng = random.Random(2026)
    n = len(values)
    samples = sorted(sum(rng.choices(values, k=n))/n for _ in range(2000))
    return {'n': n, 'effect': sum(values)/n, 'ci': [samples[50], samples[1949]]}


def analyze(rows, traces):
    trace = {t['trace_id']: t for t in traces}
    groups = defaultdict(list)
    by_case = defaultdict(dict)
    examples = []
    seen = set()
    for r in rows:
        if r['origin'] != 'ollama' or r['trace_id'] not in trace:
            raise ValueError('Нужны реальные ответы Ollama и соответствующие трассы.')
        key = (r['case_id'], r['condition'])
        if key in seen:
            raise ValueError('Повтор наблюдения')
        seen.add(key)
        result = score(r)
        kind = classify(r)
        t = trace[r['trace_id']]
        e = {k: r[k] for k in ('case_id', 'condition', 'category', 'question', 'expected', 'answer', 'prompt')}
        e.update(result, kind=kind, tokens=t.get('prompt_eval_count'), latency_ms=t.get('latency_ms'))
        groups[r['condition']].append(e)
        by_case[r['case_id']][r['condition']] = result['score']
        examples.append(e)
    stats = []
    for cond, (size, pos) in CONDITIONS.items():
        group = groups[cond]
        n = len(group)
        stats.append({'id': cond, 'label': LABELS[cond], 'records': size, 'position': pos, 'n': n,
                      'accuracy': sum(e['score'] for e in group)/n if n else None,
                      'errors': dict(Counter(e['kind'] for e in group if not e['score']))})
    short, long, delta = [], [], []
    for d in by_case.values():
        a = b = None
        if all(k in d for k in ('baseline', 'short_middle', 'short_end')):
            a = (d['baseline']+d['short_end'])/2-d['short_middle']; short.append(a)
        if all(k in d for k in ('long_start', 'long_middle', 'long_end')):
            b = (d['long_start']+d['long_end'])/2-d['long_middle']; long.append(b)
        if a is not None and b is not None:
            delta.append(b-a)
    return {'n': len(rows), 'cases': len(by_case), 'complete': len(rows)==1200 and len(delta)==200,
            'accuracy': sum(e['score'] for e in examples)/len(rows) if rows else None,
            'conditions': stats, 'effects': {'short': paired(short), 'long': paired(long), 'delta': paired(delta)},
            'examples': examples}


def main():
    data = analyze(read_jsonl(ROOT/'data/responses.jsonl'), read_jsonl(ROOT/'data/traces.jsonl'))
    (ROOT/'site/results.js').write_text('window.RESEARCH = '+json.dumps(data, ensure_ascii=False)+';\n', encoding='utf-8')
    print(f'Наблюдений: {data["n"]}; полная выборка: {data["complete"]}')
    for group in data['conditions']:
        print(group['label'], group['n'], group['accuracy'])
    print('Сайт: site/index.html')

if __name__ == '__main__':
    main()
