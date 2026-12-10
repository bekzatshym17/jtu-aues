import re
import threading
import time
from collections import defaultdict, deque
from datetime import date, datetime, timedelta, timezone

from flask import Flask, g, jsonify, render_template, request

from i18n import DEFAULT_LANG, LANGS, js_strings, translate

from calculator import THRESHOLDS, analyze_subject, exam_matrix
from ocr_reader import OcrError, read_screenshots
from platonus_parser import parse_platonus

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 20 * 1024 * 1024   # до 20 МБ на загрузку: защита от перегрузки
MAX_SHOTS = 15                            # 3 скриншота на предмет × 5 предметов
OCR_PER_MINUTE = 10                       # с одного IP
TEXT_PER_MINUTE = 30                      # вставки текста и /api/status с одного IP
MAX_TEXT = 50_000                         # настоящий журнал ~10 КБ; 1 МБ текста парсится ~10 с и вешает сервер
OCR_SLOTS = threading.Semaphore(2)        # одновременно читаем не больше 2 загрузок
_hits, _hits_lock = defaultdict(deque), threading.Lock()


def client_ip():
    """IP посетителя. На Render перед сайтом Cloudflare: его заголовки клиент подделать не может,
    а X-Forwarded-For может (Render дописывает, а не заменяет его)."""
    h = request.headers
    ip = h.get("True-Client-IP") or h.get("CF-Connecting-IP") or h.get("X-Forwarded-For") or request.remote_addr or "?"
    return ip.split(",")[0].strip()


def too_many_uploads(kind="ocr", limit=OCR_PER_MINUTE):
    """True, если с этого IP за минуту уже было limit запросов этого вида."""
    now = time.monotonic()
    with _hits_lock:
        q = _hits[(kind, client_ip())]
        while q and now - q[0] > 60:
            q.popleft()
        if len(q) >= limit:
            return True
        q.append(now)
        if len(_hits) > 5000:             # не копим память бесконечно
            for k in [k for k, v in _hits.items() if not v or now - v[-1] > 60]:
                del _hits[k]
    return False

GC = "https://togatay.goatcounter.com"  # visit counter, no cookies
CSP = ("default-src 'self'; script-src 'self' 'unsafe-inline' https://gc.zgo.at; style-src 'self' 'unsafe-inline'; "
       f"img-src 'self' data: {GC}; connect-src 'self' {GC}; media-src 'self'; object-src 'none'; base-uri 'self'; "
       "form-action 'self'; frame-ancestors 'none'")


@app.before_request
def pick_language():
    """Язык: ?lang=kk|ru (запоминаем в cookie), иначе cookie, иначе русский."""
    lang = request.args.get("lang")
    g.set_cookie = lang in LANGS
    if lang not in LANGS:
        lang = request.cookies.get("lang")
    g.lang = lang if lang in LANGS else DEFAULT_LANG


@app.after_request
def remember_language(response):
    if getattr(g, "set_cookie", False):
        response.set_cookie("lang", g.lang, max_age=60 * 60 * 24 * 365, samesite="Lax")
    h = response.headers
    h.setdefault("Content-Security-Policy", CSP)
    h.setdefault("X-Frame-Options", "DENY")
    h.setdefault("X-Content-Type-Options", "nosniff")
    h.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    h.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    h.setdefault("Strict-Transport-Security", "max-age=31536000")
    return response


@app.errorhandler(413)
def too_large(_):
    return translate(g.get("lang", DEFAULT_LANG), "an.err.big"), 413


@app.context_processor
def inject_i18n():
    lang = g.get("lang", DEFAULT_LANG)
    return {"lang": lang, "t": lambda key, **kw: translate(lang, key, **kw)}


BLANK_TYPES = ("L", "P", "LAB", "SRSP")


def blank_journal(names, types):
    """Пустой журнал в формате Platonus: для тех, у кого нет доступа к Platonus."""
    lines = []
    for i, (name, kinds) in enumerate(zip(names, types)):
        kinds = [k for k in BLANK_TYPES if k in str(kinds).split(",")]
        name = re.sub(r"\s+", " ", str(name)).strip()[:80]
        if not name:
            continue
        for j, k in enumerate(kinds):
            lines.append("\t".join(([name] if j == 0 else []) + [f"{i + 1}-{k}", "", ""]))
    return "\n".join(lines)


def build_payload(result):
    """Данные для интерактивной таблицы (их читает static/js/journal.js)."""
    def number_or_none(value):
        return value if isinstance(value, (int, float)) else None

    payload = []
    for s in result["subjects"]:
        payload.append({
            "name": s["name"],
            "rk1": number_or_none(s["rk1"]),
            "rk2": number_or_none(s["rk2"]),
            "exam": number_or_none(s["exam"]),
            "platonus": {
                "tk1_total": number_or_none(s["tk1_total"]),
                "r1": number_or_none(s["r1"]),
            },
            "components": [
                {k: c[k] for k in ("type", "type_name", "stream", "teacher", "w1", "w2")}
                for c in s["components"]
            ],
        })
    return payload


@app.route("/api/status", methods=["POST"])
def api_status():
    """Короткая сводка по каждому предмету для главной страницы. Ничего не сохраняем."""
    if too_many_uploads("text", TEXT_PER_MINUTE):
        return jsonify({"cards": [], "mode": "auto"}), 429
    data = request.get_json(silent=True) or {}
    raw = str(data.get("raw", ""))[:MAX_TEXT]
    mode = data.get("mode", "auto")
    if mode not in ("auto", "semester", "trimester", "custom") and not re.match(r"^\d+\+\d+$", str(mode)):
        mode = "auto"
    result = parse_platonus(raw, mode)
    cards = []
    for subject in result["subjects"]:
        calc = analyze_subject(subject)
        need = {m["target"]: m["need"] for m in calc["matrix"]}
        cards.append({
            "name": subject["name"],
            "rd": calc["rd_rounded"],
            "forecast": bool(calc["r2_assumed"]),
            "adm": calc["admission_req"]["status"],
            "auto": calc["automat"]["status"] if subject.get("rk1") is not None else "unknown",
            "n70": need.get(70),
            "n90": need.get(90),
            "has_need": 70 in need,
        })
    return jsonify({"cards": cards, "mode": result["mode"]})


# Академический календарь бакалавриата 2026–2027 (из Platonus). Обновлять каждый учебный год.
D = date
CALENDAR = [
    ("cal.s1", [("cal.reg", D(2026, 8, 25), D(2026, 9, 20)), ("cal.sem", D(2026, 9, 1), D(2026, 12, 13)),
                ("cal.rk1", D(2026, 10, 24), D(2026, 11, 1)), ("cal.rk2", D(2026, 12, 7), D(2026, 12, 13)),
                ("cal.exams", D(2026, 12, 14), D(2026, 12, 31)), ("cal.hol", D(2027, 1, 1), D(2027, 1, 23))]),
    ("cal.s2", [("cal.sem", D(2027, 1, 25), D(2027, 5, 15)), ("cal.rk1", D(2027, 3, 15), D(2027, 3, 20)),
                ("cal.reg", D(2027, 3, 29), D(2027, 4, 10)), ("cal.rk2", D(2027, 5, 10), D(2027, 5, 15)),
                ("cal.exams", D(2027, 5, 17), D(2027, 6, 12)), ("cal.prac", D(2027, 6, 7), D(2027, 7, 10))]),
    ("cal.s3", [("cal.reg", D(2027, 6, 7), D(2027, 6, 15)), ("cal.sem", D(2027, 6, 21), D(2027, 7, 24)),
                ("cal.rk1", D(2027, 7, 5), D(2027, 7, 10)), ("cal.rk2", D(2027, 7, 19), D(2027, 7, 24)),
                ("cal.exams", D(2027, 7, 26), D(2027, 7, 31))]),
]
COUNTDOWN = ("cal.rk1", "cal.rk2", "cal.exams", "cal.hol", "cal.sem", "cal.reg")


def today_almaty():
    return datetime.now(timezone(timedelta(hours=5))).date()   # Казахстан UTC+5, на сервере UTC


def countdown(today):
    """Что идёт сейчас и что будет дальше: список (ключ, начало, конец, идёт ли, дней)."""
    events = sorted((e for _, evs in CALENDAR for e in evs if e[0] in COUNTDOWN), key=lambda e: e[1])
    now = [(k, a, b, True, (b - today).days) for k, a, b in events if a <= today <= b and k != "cal.sem"]
    nxt = [(k, a, b, False, (a - today).days) for k, a, b in events if a > today]
    return (now + nxt)[:2]


@app.route("/")
def index():
    return render_template("index.html", js_i18n=js_strings(g.lang), cal=countdown(today_almaty()))


@app.route("/analyze", methods=["GET", "POST"])
def analyze():
    raw_text = ""
    result = None
    assumed_raw = ""
    mode = request.form.get("mode", "auto")
    ocr_warnings, ocr_error, from_shots, shot_sum = [], "", False, []
    if request.method == "POST":
        raw_text = request.form.get("raw_text", "")[:MAX_TEXT]
        if raw_text.strip() and too_many_uploads("text", TEXT_PER_MINUTE):
            ocr_error, raw_text = translate(g.lang, "an.err.slow"), ""
        names = request.form.getlist("blank_name")[:15]
        if names:
            weeks = [request.form.get(k, d) for k, d in (("blank_w1", "9"), ("blank_w2", "6"))]
            weeks = [min(15, max(3, int(w))) if str(w).isdigit() else 9 for w in weeks]
            raw_text, mode = blank_journal(names, request.form.getlist("blank_types")), f"{weeks[0]}+{weeks[1]}"
        assumed_raw = request.form.get("assumed_r2", "").strip()

        shots = [f for f in request.files.getlist("shots") if f and f.filename]
        if len(shots) > MAX_SHOTS:
            ocr_warnings.append(translate(g.lang, "an.err.many", n=MAX_SHOTS))
            shots = shots[:MAX_SHOTS]
        if shots and too_many_uploads():
            ocr_error, shots = translate(g.lang, "an.err.slow"), []
        if shots and not OCR_SLOTS.acquire(timeout=60):
            ocr_error, shots = translate(g.lang, "an.err.busy"), []
        elif shots:
            try:
                ocr = read_screenshots([f.stream for f in shots], g.lang)
                raw_text, mode = ocr["text"], ocr["mode"]
                ocr_warnings, from_shots = ocr_warnings + ocr["warnings"], True
                shot_sum = [{"name": s["name"], "types": [c["type"] for c in s["cards"]], "final": "final" in s}
                            for s in ocr["subjects"]]
            except OcrError as exc:
                ocr_error = str(exc)
            except Exception:                 # подробности только в лог сервера, не посетителю
                app.logger.exception("OCR failed")
                ocr_error = translate(g.lang, "an.err.read")
            finally:
                OCR_SLOTS.release()

        assumed = None
        if assumed_raw:
            try:
                assumed = float(assumed_raw.replace(",", "."))
                assumed = max(0.0, min(100.0, assumed))
            except ValueError:
                assumed = None

        result = parse_platonus(raw_text, mode) if raw_text.strip() else None
        if result and names:  # пустой журнал: сверять с Platonus нечего
            result["warnings"], result["ok"] = [], True
            for s in result["subjects"]:
                s["warnings"] = []
        for subject in (result["subjects"] if result else []):
            subject["calc"] = analyze_subject(subject, assumed_r2=assumed)

    payload = build_payload(result) if result else []
    return render_template(
        "analyze.html", raw_text="" if request.form.getlist("blank_name") else raw_text, result=result,
        assumed_raw=assumed_raw, payload=payload, mode=mode,
        ocr_warnings=ocr_warnings, ocr_error=ocr_error, from_shots=from_shots, shot_sum=shot_sum, max_shots=MAX_SHOTS,
        js_i18n=js_strings(g.lang),
    )


@app.route("/table")
def table():
    rows = [{"rd": rd, "cells": exam_matrix(rd)} for rd in range(50, 101)]
    return render_template("table.html", rows=rows, thresholds=THRESHOLDS)


@app.route("/gpa")
def gpa():
    return render_template("gpa.html")


@app.route("/rules")
def rules():
    return render_template("rules.html")


@app.route("/where")
def where():
    return render_template("where.html", calendar=CALENDAR, today=today_almaty())


@app.route("/fx")
def fx():
    return render_template("fx.html")


@app.route("/help")
def help_page():
    return render_template("help.html")


if __name__ == "__main__":
    app.run()
