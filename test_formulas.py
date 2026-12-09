"""Формулы сайта = формулы регламента и файла деканата «ЖТУ пример на Excel.xlsx».
Если этот тест упал, расчёт изменился: студент может получить неверную оценку.
Запуск: python test_formulas.py"""
from calculator import WEIGHTS, final_grade, letter_for, rating, tk_total
from platonus_parser import analyze_weeks

NP = "н.п."


def tk(cells):
    """Excel: =AVERAGE(IF(x="н",0,IF(x="н.п.","",x))) — «н» = 0, «н.п.» не считается."""
    w = analyze_weeks(cells)
    return sum(w["grades"]) / (len(w["grades"]) + w["empty"])


def close(a, b):
    return abs(a - b) < 1e-6


# Весовые коэффициенты К1–К5 из Excel
assert WEIGHTS[frozenset({"L", "P", "LAB", "SRSP"})] == {"L": 0.2, "P": 0.3, "LAB": 0.3, "SRSP": 0.2}
assert WEIGHTS[frozenset({"L", "P", "SRSP"})] == {"L": 0.3, "P": 0.5, "SRSP": 0.2}
assert WEIGHTS[frozenset({"L", "LAB", "SRSP"})] == {"L": 0.3, "LAB": 0.5, "SRSP": 0.2}
assert WEIGHTS[frozenset({"P", "SRSP"})] == {"P": 0.9, "SRSP": 0.1}
assert WEIGHTS[frozenset({"L", "SRSP"})] == {"L": 0.5, "SRSP": 0.5}


def subject(rows, which):
    return {"components": [{"type": t, which: tk(c)} for t, c in rows]}


# Лист 3: Физика, 10 недель, К2 (L + P + SRSP)
w1 = [("L", [NP, NP, "н", NP, NP]), ("P", [NP, NP, "н", "65", "н"]), ("SRSP", [NP, NP, "50", NP, "60"])]
w2 = [("L", [NP, NP, NP, "50", NP]), ("P", [NP, "70", "н", "50", "80"]), ("SRSP", [NP, NP, NP, "70", "80"])]
assert [round(tk(c), 6) for _, c in w1] == [0, 21.666667, 55]
assert [tk(c) for _, c in w2] == [50, 50, 75]
t1, _ = tk_total(subject(w1, "tk1"), "tk1")
t2, _ = tk_total(subject(w2, "tk2"), "tk2")
assert close(t1, 21.833333333333336) and close(t2, 55)
r1, r2 = rating(t1, 70), rating(t2, 80)
assert close(r1, 36.283333333333331) and close(r2, 62.5)
assert close((r1 + r2) / 2, 49.391666666666666)          # < 50 — «недоп.»

# Лист 3: Казахский язык, К4 (P + SRSP)
w1 = [("P", [NP, NP, "н", "95", "80"]), ("SRSP", [NP, NP, "н", "65", NP])]
w2 = [("P", [NP, "50", "55", "60", "80"]), ("SRSP", [NP, NP, "н", "80", NP])]
t1, _ = tk_total(subject(w1, "tk1"), "tk1")
t2, _ = tk_total(subject(w2, "tk2"), "tk2")
assert close(t1, 55.75) and close(t2, 59.125)
r1, r2 = rating(t1, 70), rating(t2, 80)
assert close(r1, 60.024999999999999) and close(r2, 65.387499999999989)
rd = (r1 + r2) / 2
assert close(rd, 62.70625)
io = final_grade(rd, 90)
assert close(io, 73.62375) and letter_for(io)[0] == "C+"

# Лист 1: Huawei, 15 недель, К1 (все виды)
w1 = [("L", [NP, NP, "н", NP, NP, NP, NP]), ("LAB", [NP, NP, "н", "70", "60", "20", "80"]),
      ("P", [NP, NP, "н", "65", "н", "50", "50"]), ("SRSP", [NP, NP, NP, NP, "60", "30", NP])]
assert [tk(c) for _, c in w1] == [0, 46, 33, 45]
t1, _ = tk_total(subject(w1, "tk1"), "tk1")
assert close(t1, 32.7) and close(rating(t1, 70), 43.89)
w2 = [("L", [NP, NP, NP, "80", NP, NP, NP, NP]), ("LAB", [NP, "70", NP, NP, "85", "70", "50", "80"]),
      ("P", [NP, "70", NP, NP, "70", "50", "80", "69"]), ("SRSP", [NP, NP, NP, "70", NP, NP, NP, "70"])]
assert [tk(c) for _, c in w2] == [80, 71, 67.8, 70]
# В Excel (ячейка Y6) ошибка: «+C35» вместо «+X9*C35». По формуле регламента:
t2, _ = tk_total(subject(w2, "tk2"), "tk2")
assert close(t2, 80 * 0.2 + 71 * 0.3 + 67.8 * 0.3 + 70 * 0.2)

# Итоговая оценка и буквы (Excel AG6: 53.439 и экзамен 95)
assert close(final_grade(53.439, 95), 70.0634) and letter_for(70.0634)[0] == "C+"
print("OK")
