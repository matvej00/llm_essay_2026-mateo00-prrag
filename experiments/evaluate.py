import re


def _normalize_num(raw: str) -> str:
    cleaned = raw.replace(" ", "").replace("\u00a0", "").replace(",", ".")
    if cleaned.endswith("."):
        cleaned = cleaned[:-1]
    try:
        val = float(cleaned)
        if val.is_integer():
            return str(int(val))
        return str(val)
    except ValueError:
        return cleaned


def score(record: dict) -> dict:
    answer = str(record.get("answer", "")).strip()
    expected = _normalize_num(str(record.get("expected", "")).strip())

    if not answer:
        return {"score": 0.0, "reason": "Пустой ответ модели"}

    # 1. Приоритет: явный финальный маркер "Ответ: <число>"
    explicit = re.findall(r"(?:ответ|итог|result|answer)\s*[:=\-—]?\s*\**\s*(-?\d[\d\s\u00a0]*(?:[.,]\d+)?)", answer, flags=re.IGNORECASE)
    if explicit:
        extracted = _normalize_num(explicit[-1])
        if extracted == expected:
            return {"score": 1.0, "reason": f"Точное совпадение по маркеру 'Ответ': {extracted}"}
        return {"score": 0.0, "reason": f"Неверное число после маркера 'Ответ': получено {extracted}, ожидалось {expected}"}

    # 2. Запасной вариант: последнее число в тексте ответа
    numbers = re.findall(r"-?\d+(?:[.,]\d+)?", answer.replace("\u00a0", " "))
    if not numbers:
        return {"score": 0.0, "reason": "В ответе не найдено ни одного числа"}

    last_num = _normalize_num(numbers[-1])
    if last_num == expected:
        return {"score": 1.0, "reason": f"Последнее число в ответе совпало с эталоном: {last_num}"}

    return {"score": 0.0, "reason": f"Последнее число в ответе ({last_num}) не совпадает с эталоном ({expected})"}
