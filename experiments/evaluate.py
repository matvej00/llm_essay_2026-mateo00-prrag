"""Оценка отдельного наблюдения без вызова модели."""
import re


def classify(record):
    answer = record['answer'].strip()
    expected = str(record['expected']).strip()
    if answer == expected:
        return 'correct'
    if not answer:
        return 'empty'
    codes = re.findall(r'(?<!\d)\d{6}(?!\d)', answer)
    if codes == [expected]:
        return 'format'
    if re.fullmatch(r'\d{6}', answer):
        return 'wrong_code'
    if len(codes) > 1:
        return 'multiple_codes'
    return 'other'


def score(record):
    kind = classify(record)
    reasons = {'correct': 'Точное совпадение с эталоном', 'empty': 'Пустой ответ',
               'format': 'Верный код, но нарушен требуемый формат',
               'wrong_code': 'Возвращён другой шестизначный код',
               'multiple_codes': 'Возвращено несколько кодов',
               'other': 'Не получен однозначный ответ в требуемом формате'}
    return {'score': float(kind == 'correct'), 'reason': reasons[kind]}
