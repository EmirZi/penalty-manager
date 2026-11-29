"""Автоматические уведомления: ровно одно по каждому взысканию, с повторами при сбоях."""
import threading
import uuid
from datetime import datetime, timedelta

from services import discord_service as discord
from services import penalty_service as ps
from services import timeutil
from services.storage import store

_check_lock = threading.Lock()
HISTORY_LIMIT = 5000


def _history(kind, pid, who, ok, err, attempt):
    store.data["notification_history"].append({
        "id": uuid.uuid4().hex[:12], "at": timeutil.iso_now(), "kind": kind, "penalty_id": pid,
        "employee": who, "ok": ok, "error": err, "attempt": attempt})
    del store.data["notification_history"][:-HISTORY_LIMIT]


def _candidates():
    now = timeutil.now()
    ids = []
    with store.lock:
        for p in store.data["penalties"]:
            n = p["notification"]
            if n["sent"] or not ps.notification_due(p, now):
                continue
            nxt = n.get("next_attempt_at")
            if nxt and datetime.fromisoformat(nxt) > now:
                continue
            ids.append(p["id"])
    return ids


def _send_one(pid):
    with store.lock:
        p = ps._find(pid)
        if not p or p["notification"]["sent"] or not ps.notification_due(p):
            return None
        item = ps.decorate(p, ps._find_emp(p["employee_id"]))
        emp, name = item["employee"], store.data["settings"]["system_name"]
    ok, err = discord.send_embed(discord.penalty_embed(item, emp, name))
    with store.lock:
        p = ps._find(pid)
        if not p:
            return ok
        n = p["notification"]
        n["attempts"] += 1
        if ok:
            n.update(sent=True, sent_at=timeutil.iso_now(), last_error=None, next_attempt_at=None)
        else:
            delay = min(5 * 2 ** (n["attempts"] - 1), 120)  # 5, 10, 20 … максимум 120 минут
            n.update(last_error=err, next_attempt_at=(timeutil.now() + timedelta(minutes=delay)).isoformat(timespec="seconds"))
        _history("auto", pid, emp["name"], ok, err, n["attempts"])
        store.save("penalties", "notification_history")
    return ok


def run_check():
    """Вызывается планировщиком каждую минуту и при старте (догоняет пропущенное)."""
    if not _check_lock.acquire(blocking=False):
        return "Проверка уже выполняется"
    try:
        s = store.data["settings"]
        if not s.get("discord_enabled"):
            result = "Discord-уведомления отключены"
        elif not discord.get_webhook():
            result = "Webhook не задан"
        else:
            sent = failed = 0
            for pid in _candidates():
                r = _send_one(pid)
                sent += r is True
                failed += r is False
            result = f"Отправлено: {sent}, ошибок: {failed}" if (sent or failed) else "Новых уведомлений нет"
        with store.lock:
            s["last_check"], s["last_check_result"] = timeutil.iso_now(), result
            store.save("settings")
        return result
    finally:
        _check_lock.release()


def send_test():
    name = store.data["settings"]["system_name"]
    ok, err = discord.send_embed(discord.test_embed(name))
    with store.lock:
        _history("test", None, "—", ok, err, 1)
        store.save("notification_history")
    return ok, err or "Тестовое сообщение отправлено"
