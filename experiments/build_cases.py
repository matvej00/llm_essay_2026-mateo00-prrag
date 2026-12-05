import json
from pathlib import Path
import random

random.seed(42)

cases = []

# 1. Одношаговые задачи (115 шт.) — проверка на overthinking
names = ["Алексей", "Мария", "Дмитрий", "Елена", "Иван", "Ольга", "Сергей", "Анна"]
items = ["тетрадей", "яблок", "карандашей", "книг", "наклеек", "деталей"]

for i in range(115):
    name = random.choice(names)
    item = random.choice(items)
    if i % 3 == 0:
        a = random.randint(14, 89)
        b = random.randint(12, 75)
        q = f"У {name}а было {a} {item}, а потом ему подарили ещё {b} {item}. Сколько всего {item} стало у {name}а?"
        ans = str(a + b)
    elif i % 3 == 1:
        a = random.randint(45, 150)
        b = random.randint(11, 44)
        q = f"В коробке лежало {a} {item}. {name} забрал оттуда {b} {item}. Сколько {item} осталось в коробке?"
        ans = str(a - b)
    else:
        a = random.randint(6, 18)
        b = random.randint(4, 15)
        q = f"В каждом из {a} одинаковых пакетов лежит по {b} {item}. Сколько всего {item} во всех пакетах?"
        ans = str(a * b)
    cases.append({
        "case_id": f"c_{len(cases)+1:03d}",
        "question": q,
        "expected": ans,
        "category": "one_step"
    })

# 2. Многошаговые задачи в стиле GSM8K (120 шт.)
for i in range(120):
    t = i % 4
    if t == 0:
        p1 = random.randint(12, 35)
        k1 = random.randint(2, 5)
        p2 = random.randint(15, 40)
        k2 = random.randint(2, 4)
        money = p1 * k1 + p2 * k2 + random.randint(10, 90)
        q = (f"В магазине ручка стоит {p1} рублей, а блокнот — {p2} рублей. "
             f"Покупатель купил {k1} ручек и {k2} блокнота, расплатившись купюрами на сумму {money} рублей. "
             f"Сколько рублей сдачи он должен получить?")
        ans = str(money - (p1 * k1 + p2 * k2))
    elif t == 1:
        v1 = random.randint(40, 70)
        t1 = random.randint(2, 4)
        v2 = random.randint(50, 85)
        t2 = random.randint(2, 5)
        q = (f"Автомобиль сначала ехал {t1} часа со скоростью {v1} км/ч, а затем ещё {t2} часа со скоростью {v2} км/ч. "
             f"Какое общее расстояние в километрах проехал автомобиль за всё это время?")
        ans = str(v1 * t1 + v2 * t2)
    elif t == 2:
        total = random.randint(80, 200)
        day1 = random.randint(15, 35)
        diff = random.randint(5, 20)
        day2 = day1 + diff
        q = (f"В книге {total} страниц. В первый день ученик прочитал {day1} страниц, "
             f"а во второй день — на {diff} страниц больше, чем в первый. "
             f"Сколько страниц ему осталось прочитать?")
        ans = str(total - (day1 + day2))
    else:
        boxes = random.randint(4, 9)
        per_box = random.randint(10, 20)
        broken = random.randint(3, 12)
        pack = random.randint(4, 8)
        good = boxes * per_box - broken
        good = (good // pack) * pack
        broken = boxes * per_box - good
        q = (f"На склад привезли {boxes} ящиков по {per_box} кружек в каждом. При разгрузке {broken} кружек разбились, "
             f"а остальные разложили в подарочные наборы по {pack} кружек в каждый. Сколько наборов получилось?")
        ans = str(good // pack)

    cases.append({
        "case_id": f"c_{len(cases)+1:03d}",
        "question": q,
        "expected": ans,
        "category": "multi_step"
    })

# 3. Логические ловушки и неочевидные формулировки (115 шт.)
for i in range(115):
    t = i % 4
    if t == 0:
        # Вариация задачи про биту и мяч (интуитивный неверный ответ: total - diff)
        ball = random.randint(5, 30)
        diff = random.randint(40, 120)
        bat = ball + diff
        total = bat + ball
        q = (f"Клавиатура и мышь вместе стоят {total} рублей. Клавиатура дороже мыши на {diff} рублей. "
             f"Сколько рублей стоит мышь?")
        ans = str(ball)
    elif t == 1:
        # Задача про возраст (разница в возрасте не меняется)
        age_now = random.randint(8, 16)
        mult = random.randint(2, 4)
        parent_now = age_now * mult
        future_age = age_now + random.randint(10, 25)
        ans = str(future_age + (parent_now - age_now))
        q = (f"Сейчас сыну {age_now} лет, а отец в {mult} раза старше его. "
             f"Сколько лет будет отцу, когда сыну исполнится {future_age} лет?")
    elif t == 2:
        # Улитка / подъем с откатом
        up = random.randint(4, 7)
        down = random.randint(1, 3)
        days = random.randint(4, 8)
        height = (days - 1) * (up - down) + up
        q = (f"Робот-мойщик за день поднимается по стене на {up} метров вверх, а за ночь сползает на {down} метров вниз. "
             f"На какой по счёту день робот впервые достигнет высоты {height} метров, если стартует с земли?")
        ans = str(days)
    else:
        # Скидка и наценка (не возвращают к исходной цене)
        base = random.choice([200, 400, 500, 600, 800, 1000])
        p = random.choice([10, 20, 50])
        after_up = base * (100 + p) // 100
        after_down = after_up * (100 - p) // 100
        q = (f"Товар стоил {base} рублей. Сначала его цену повысили на {p}%, "
             f"а затем новую цену снизили на {p}%. Сколько рублей стал стоить товар?")
        ans = str(after_down)

    cases.append({
        "case_id": f"c_{len(cases)+1:03d}",
        "question": q,
        "expected": ans,
        "category": "logic_trap"
    })

Path("data").mkdir(exist_ok=True)
with open("../data/cases.jsonl", "w", encoding="utf-8") as f:
    for row in cases:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")

print(f"Сохранено {len(cases)} задач в data/cases.jsonl")
