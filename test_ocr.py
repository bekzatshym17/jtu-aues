"""Логика чтения скриншотов без Tesseract: слова подставлены как с реальных скриншотов
Platonus (iPhone, через WhatsApp). Запуск: python test_ocr.py"""
import io

from PIL import Image

import ocr_reader

COLS1 = [137 + i * 42 for i in range(9)] + [510]      # Неделя 1..9, ТК
COLS2 = [145 + i * 61 for i in range(6)] + [510]      # Неделя 10..15, ТК


def line(y, *items):
    return [{"text": t, "cx": x, "cy": y, "h": 20, "line": (y, 0, 0)} for t, x in items if t]


def card(y, code, teacher, w1, tk1, w2, tk2):
    out = line(y, *[(w, 60 + i * 80) for i, w in enumerate(code.split())])
    out += line(y + 30, ("Преподаватель:", 90), (teacher, 230))
    out += line(y + 60, ("Неделя", 80), *[(str(i + 1), x) for i, x in enumerate(COLS1[:-1])], ("ТК", 510))
    out += line(y + 85, ("Оценка", 80), *zip(w1 + [tk1], COLS1))
    out += line(y + 120, ("Неделя", 80), *[(str(i + 10), x) for i, x in enumerate(COLS2[:-1])], ("ТК", 510))
    out += line(y + 145, ("Оценка", 80), *zip(w2 + [tk2], COLS2))
    return out


NP = "н.п."
L = ("Бердибаев Р.Ш.", [NP] * 7 + ["80", NP], "80.00", [NP] * 5 + ["80"], "80.00")
LAB = ("Кенгесбаева С.С.", [NP] * 3 + ["83", "82", "86", "80", "80", "80"], "82.00", ["75", "100", "70", "85", "85", ""], "69.00")
SRSP = ("Бердибаев Р.Ш.", [NP] * 7 + ["85", NP], "85.00", [NP] * 5 + [""], "")
P = ("Кенгесбаева С.С.", [NP] * 3 + ["90", "90", "83", "83", "80", "80"], "84.00", ["87", "87", "85", "30", "", ""], "48.00")
HEAD = line(40, ("08:38", 80)) + line(100, ("Журнал", 280), ("(ЖТУ)", 360)) + line(185, ("Текущие", 90), ("оценки", 170), ("Итоговые", 300), ("оценки", 390))

SHOTS = {
    # 1: название в две строки, L, Lab, SRSP
    1: HEAD + line(272, ("Основы", 100), ("аппаратной", 200), ("защиты", 300), ("[ult", 510)) + line(306, ("информации", 110), ("Ш", 510))
       + card(408, "FHIP 22142-11-L", *L) + card(670, "FHIP 22141-89-Lab", *LAB) + card(932, "FHIP 22142-2-SRSP", *SRSP),
    # 2: итоговые оценки
    2: HEAD + line(272, ("Основы", 100), ("аппаратной", 200), ("защиты", 300)) + line(306, ("информации", 110))
       + sum((line(y, *[(w, 60 + i * 60) for i, w in enumerate(k.split())], (v, 535)) for y, k, v in (
           (402, "Рубежные контроли 1", "80"), (444, "Рейтинг 1", "82.0"), (487, "ТК 1 общий", "80"),
           (540, "Рубежные контроли 2", ""), (576, "Рейтинг 2", ""), (615, "ТК 2 общий", "80"),
           (694, "Рейтинг допуска", "41"), (809, "Экзамен", "недоп."), (888, "Итоговая оценка", "0"))), []),
    # 3: прокрутили вниз: Lab и SRSP повторяются, код FHIP прочитан как «EH», внизу P
    3: line(40, ("08:39", 80)) + line(100, ("Журнал", 280), ("(ЖТУ)", 360))
       + card(408, "EH 22141-89-Lab", *LAB) + card(670, "FHIP 22142-2-SRSP", *SRSP) + card(932, "FHIP 22142-40-P", *P),
}


def fake_tesseract(image):
    return SHOTS[image.height // 100]


ocr_reader._run_tesseract = fake_tesseract


def shot(n):
    buf = io.BytesIO()
    Image.new("RGB", (ocr_reader.TARGET_WIDTH, n * 100 + 50), "white").save(buf, "PNG")
    buf.seek(0)
    return buf


res = ocr_reader.read_screenshots([shot(1), shot(2), shot(3)])
subs = res["subjects"]
assert len(subs) == 1, [s["name"] for s in subs]
assert subs[0]["name"] == "Основы аппаратной защиты информации", subs[0]["name"]
assert [c["type"] for c in subs[0]["cards"]] == ["L", "Lab", "SRSP", "P"]
assert all(c["stream"].startswith("FHIP ") for c in subs[0]["cards"])
assert subs[0]["final"]["rk1"] == "80" and subs[0]["final"]["exam"] == "недоп."
assert not [w for w in res["warnings"] if "EH" in w or "названия" in w], res["warnings"]

# порядок не важен: итоговые первыми
for order in ([2, 3, 1], [3, 1, 2], [3, 2, 1]):
    subs = ocr_reader.read_screenshots([shot(n) for n in order])["subjects"]
    assert len(subs) == 1 and sorted(c["type"] for c in subs[0]["cards"]) == ["L", "Lab", "P", "SRSP"], order
    assert subs[0]["name"] == "Основы аппаратной защиты информации" and subs[0]["final"]["rk1"] == "80", order
print("OK")
