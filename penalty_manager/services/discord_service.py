"""Отправка в Discord через Webhook (только с сервера). URL хранится в .env и не попадает в браузер."""
import os
import re
import time
from datetime import datetime, timezone

import requests
from dotenv import set_key

from config import ENV_PATH

WEBHOOK_RE = re.compile(r"^https://(?:(?:ptb|canary)\.)?discord(?:app)?\.com/api/(?:v\d+/)?webhooks/\d+/[A-Za-z0-9_\-]+/?$")
RED = 0xE11D2E


def get_webhook():
    return os.environ.get("DISCORD_WEBHOOK_URL", "").strip()


def set_webhook(url):
    url = url.strip()
    set_key(str(ENV_PATH), "DISCORD_WEBHOOK_URL", url)
    os.environ["DISCORD_WEBHOOK_URL"] = url


def mask(url):
    m = re.search(r"/webhooks/(\d+)/", url or "")
    return f"…/webhooks/{m.group(1)}/••••••••" if m else ""


def _fmt(s):
    return ".".join(reversed(s.split("-")))


def _cut(v, n=1000):
    v = str(v or "—")
    return v if len(v) <= n else v[: n - 1] + "…"


def penalty_embed(p, emp, system_name):
    fields = [
        ("Сотрудник", emp["name"], True), ("ID", emp["game_id"], True), ("Должность", emp["rank"], True),
        ("Отдел", emp["department"], True), ("Взыскание", p["type"], True), ("Дата выдачи", _fmt(p["issued_date"]), True),
        ("Отработка до", _fmt(p["work_until"]) + " включительно", True), ("Дата обновления", _fmt(p["update_date"]), True),
        ("Выдал", p["issued_by"], True), ("Причина", p["reason"], False),
    ]
    return {
        "title": "🔴 ТРЕБУЕТСЯ ОБНОВЛЕНИЕ ВЗЫСКАНИЯ",
        "description": "⚠️ Необходимо обновить информацию о взыскании в системе.",
        "color": RED,
        "fields": [{"name": n, "value": _cut(v), "inline": i} for n, v, i in fields],
        "footer": {"text": system_name},
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


def test_embed(system_name):
    return {"title": "✅ Тестовое уведомление", "description": "Связь с Discord настроена корректно.", "color": RED,
            "footer": {"text": system_name}, "timestamp": datetime.now(timezone.utc).isoformat()}


def send_embed(embed):
    """-> (ok, ошибка). Текст ошибки никогда не содержит URL вебхука."""
    url = get_webhook()
    if not url:
        return False, "Webhook URL не задан"
    payload = {"embeds": [embed], "allowed_mentions": {"parse": []}}
    for attempt in range(2):
        try:
            r = requests.post(url, params={"wait": "true"}, json=payload, timeout=10)
        except requests.RequestException as e:
            return False, f"Сетевая ошибка ({type(e).__name__})"
        if r.status_code == 429 and attempt == 0:
            try:
                wait = float(r.json().get("retry_after", 1))
            except Exception:
                wait = 1
            time.sleep(min(wait, 5))
            continue
        if r.status_code in (200, 204):
            return True, None
        return False, f"HTTP {r.status_code}: {r.text[:150]}"
    return False, "HTTP 429: превышен лимит запросов Discord"


def check_connection():
    url = get_webhook()
    if not url:
        return False, "Webhook URL не задан"
    try:
        r = requests.get(url, timeout=10)
    except requests.RequestException as e:
        return False, f"Сетевая ошибка ({type(e).__name__})"
    if r.status_code == 200:
        try:
            return True, f"Соединение установлено (вебхук «{r.json().get('name', '?')}»)"
        except Exception:
            return True, "Соединение установлено"
    return False, f"Discord ответил HTTP {r.status_code} — проверьте URL вебхука"
