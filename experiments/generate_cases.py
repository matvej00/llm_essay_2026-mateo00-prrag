"""Создание 200 уникальных задач; не генерирует ответы модели."""
from experiments.design import ROOT, make_cases, read_jsonl, write_jsonl


def main():
    path = ROOT / 'data/cases.jsonl'
    cases = list(make_cases())
    if path.exists() and read_jsonl(path) != cases:
        raise SystemExit('Существующий набор отличается. Не перезаписываем данные исследования.')
    write_jsonl(path, cases)
    print(f'Подготовлено {len(cases)} заданий: {path}')


if __name__ == '__main__':
    main()
