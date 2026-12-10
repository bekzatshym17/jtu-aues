"""Быстрая самопроверка сайта: python test_site.py (без pytest). Ничего не сохраняет."""
import io

from PIL import Image

import app as site
from calculator import exam_matrix, exam_needed, letter_for, rating, round_half_up
from i18n import STRINGS

# Формулы регламента
assert round_half_up(41.5) == 42
assert abs(rating(80, 90) - 83) < 1e-9                  # Р = 0,7·ТК + 0,3·РК
assert exam_needed(70, 70) == 70                        # ИО = 0,6·РД + 0,4·ИК
assert exam_matrix(100)[0] == {"target": 70, "need": 50}  # меньше 50 на экзамене нельзя
assert exam_matrix(50)[-1]["need"] is None              # 95 при РД 50 недостижимо
assert letter_for(94.5) == ("A", 4.0) and letter_for(49.4) == ("FX", 0.5)

# У каждого текста есть и русский, и казахский вариант
assert all(isinstance(v, tuple) and len(v) == 2 and all(v) for v in STRINGS.values())

c = site.app.test_client()
for page in ["/", "/analyze", "/table", "/gpa", "/rules", "/help", "/where", "/fx"]:
    r = c.get(page + "?lang=kk")
    assert r.status_code == 200, page
    assert r.headers["X-Frame-Options"] == "DENY" and "frame-ancestors" in r.headers["Content-Security-Policy"]
assert c.get("/diag").status_code == 404
assert c.get("/static/img/qr.svg").status_code == 200 and "img/qr.svg" in r.get_data(as_text=True)
assert "gc.zgo.at" in r.headers["Content-Security-Policy"] and "togatay.goatcounter.com/count" in r.get_data(as_text=True)

# Защита загрузок
big = c.post("/analyze?lang=kk", data={"shots": (io.BytesIO(b"x" * (21 * 1024 * 1024)), "a.png")})
assert big.status_code == 413
buf = io.BytesIO()
Image.new("L", (8000, 8000)).save(buf, "PNG")            # 64 млн пикселей — «бомба»
buf.seek(0)
assert "Файлды сурет ретінде ашу мүмкін болмады" in c.post("/analyze?lang=kk", data={"shots": (buf, "b.png")}).get_data(as_text=True)

site.read_screenshots = lambda files, lang: {"text": "", "mode": "auto", "warnings": [], "subjects": []}
many = c.post("/analyze?lang=kk", data={"shots": [(io.BytesIO(b"x"), f"{i}.png") for i in range(17)]})
assert "Тек алғашқы 15 скриншот" in many.get_data(as_text=True)
blank = c.post("/analyze?lang=kk", data={"blank_name": ["Python", "Физика"], "blank_types": ["L,LAB,SRSP", "L,P,SRSP"]})
assert blank.status_code == 200 and 'id="payload"' in blank.get_data(as_text=True)
weeks = c.post("/analyze?lang=kk", data={"blank_name": ["Python"], "blank_types": ["L"], "blank_w1": "7", "blank_w2": "9"}).get_data(as_text=True)
assert "не удалось прочитать" not in weeks and '"w1": ["", "", "", "", "", "", ""]' in weeks and '"w2": ["", "", "", "", "", "", "", "", ""]' in weeks
payload = site.build_payload(site.parse_platonus(site.blank_journal(["Python"], ["L,LAB,SRSP"]), "semester"))
assert [c["type"] for c in payload[0]["components"]] == ["L", "LAB", "SRSP"] and len(payload[0]["components"][0]["w1"]) == 9
site._hits.clear()
for _ in range(site.OCR_PER_MINUTE):
    c.post("/analyze", data={"shots": (io.BytesIO(b"x"), "a.png")}, headers={"X-Forwarded-For": "1.2.3.4"})
slow = c.post("/analyze?lang=kk", data={"shots": (io.BytesIO(b"x"), "a.png")}, headers={"X-Forwarded-For": "1.2.3.4"})
assert "Бір минутта тым көп жүктеу" in slow.get_data(as_text=True)
assert site.OCR_SLOTS.acquire(blocking=False) and site.OCR_SLOTS.acquire(blocking=False)  # слоты вернулись
site.OCR_SLOTS.release(); site.OCR_SLOTS.release()

from datetime import date
assert [(k, live, n) for k, _, _, live, n in site.countdown(date(2026, 12, 10))] == [("cal.rk2", True, 3), ("cal.exams", False, 4)]
assert site.countdown(date(2027, 8, 15)) == []   # календарь кончился: блок не показываем
assert 'id="calendar"' in c.get("/where").get_data(as_text=True)

# Безопасность: лимит текстовых запросов, обрезка огромной вставки, подделка X-Forwarded-For не помогает
site._hits.clear()
codes = [c.post("/api/status", json={"raw": "x"}, headers={"X-Forwarded-For": f"9.9.9.{i}", "CF-Connecting-IP": "5.5.5.5"}).status_code
         for i in range(site.TEXT_PER_MINUTE + 1)]
assert codes[-1] == 429 and codes[-2] == 200, codes
site._hits.clear()
import platonus_parser
assert platonus_parser.LAYOUT_RE.match("5000000+1") is None and platonus_parser.LAYOUT_RE.match("9+6")
seen = []
real_parse = site.parse_platonus
site.parse_platonus = lambda raw, mode: seen.append(len(raw)) or real_parse(raw, mode)
c.post("/analyze", data={"raw_text": "a" * 2_000_000})
site.parse_platonus = real_parse
assert seen == [site.MAX_TEXT], seen
site._hits.clear()

print("OK")
