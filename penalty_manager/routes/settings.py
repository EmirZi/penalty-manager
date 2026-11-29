import json
import re
from zoneinfo import ZoneInfo, available_timezones

from flask import Blueprint, Response, flash, g, redirect, render_template, request, send_from_directory, url_for

from config import BACKUP_DIR
from services import audit_service, backup_service, notification_service, scheduler, timeutil
from services import discord_service as discord
from services.auth_service import admin_required
from services.storage import store

bp = Blueprint("settings", __name__)
TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
PUBLIC_KEYS = ("system_name", "discord_enabled", "notify_time", "timezone", "backup_enabled", "backup_interval_hours", "backup_keep")


@bp.before_request
@admin_required
def _only_admin():
    return None


@bp.route("/settings")
def index():
    wh = discord.get_webhook()
    return render_template(
        "settings.html", s=store.data["settings"], webhook_mask=discord.mask(wh), webhook_set=bool(wh),
        backups=backup_service.list_backups(), history=list(reversed(store.data["notification_history"][-15:])),
        timezones=sorted(available_timezones()) or ["Asia/Bishkek", "UTC"])


@bp.route("/settings/save", methods=["POST"])
def save():
    f, errors = request.form, []
    name = f.get("system_name", "").strip()[:60] or "Учёт взысканий"
    tz = f.get("timezone", "").strip()
    try:
        ZoneInfo(tz)
    except Exception:
        errors.append("Неизвестный часовой пояс")
    if not TIME_RE.match(f.get("notify_time", "")):
        errors.append("Время проверки укажите в формате ЧЧ:ММ")
    try:
        interval, keep = int(f.get("backup_interval_hours", "")), int(f.get("backup_keep", ""))
        if not (1 <= interval <= 168 and 5 <= keep <= 500):
            raise ValueError
    except ValueError:
        errors.append("Интервал копирования: 1–168 ч; хранить копий: 5–500")
    new_url = f.get("webhook", "").strip()
    if new_url and not discord.WEBHOOK_RE.match(new_url):
        errors.append("Некорректный Discord Webhook URL")
    will_have_hook = (bool(new_url) or bool(discord.get_webhook())) and not f.get("clear_webhook")
    if f.get("discord_enabled") and not will_have_hook:
        errors.append("Чтобы включить уведомления, укажите Webhook URL")
    if errors:
        for e in errors:
            flash(e, "error")
        return redirect(url_for("settings.index"))
    if f.get("clear_webhook"):
        discord.set_webhook("")
    elif new_url:
        discord.set_webhook(new_url)
    with store.lock:
        s = store.data["settings"]
        old = {k: s.get(k) for k in PUBLIC_KEYS}
        s.update(system_name=name, timezone=tz, notify_time=f["notify_time"], discord_enabled=bool(f.get("discord_enabled")),
                 backup_enabled=bool(f.get("backup_enabled")), backup_interval_hours=interval, backup_keep=keep)
        new = {k: s.get(k) for k in PUBLIC_KEYS}
        store.save("settings")
    diff_o = {k: old[k] for k in old if old[k] != new[k]}
    note = "Webhook изменён" if (new_url or f.get("clear_webhook")) else ""
    if diff_o or note:
        audit_service.log(g.user["username"], "settings.update", "settings", "main", diff_o, {k: new[k] for k in diff_o}, note)
    scheduler.schedule_backup()
    flash("Настройки сохранены", "ok")
    return redirect(url_for("settings.index"))


@bp.route("/settings/discord-test", methods=["POST"])
def discord_test():
    ok, msg = notification_service.send_test()
    flash(msg, "ok" if ok else "error")
    return redirect(url_for("settings.index"))


@bp.route("/settings/discord-check", methods=["POST"])
def discord_check():
    ok, msg = discord.check_connection()
    flash(msg, "ok" if ok else "error")
    return redirect(url_for("settings.index"))


@bp.route("/settings/run-check", methods=["POST"])
def run_check():
    flash("Проверка выполнена: " + notification_service.run_check(), "ok")
    return redirect(url_for("settings.index"))


@bp.route("/settings/backup", methods=["POST"])
def backup_now():
    flash(f"Создана копия {backup_service.create_backup('manual')}", "ok")
    return redirect(url_for("settings.index"))


@bp.route("/settings/backup/<name>")
def backup_download(name):
    if not backup_service.NAME_RE.match(name):
        flash("Недопустимое имя файла", "error")
        return redirect(url_for("settings.index"))
    return send_from_directory(BACKUP_DIR, name, as_attachment=True)


@bp.route("/settings/export")
def export():
    body = json.dumps(backup_service.export_data(), ensure_ascii=False, indent=2)
    name = f"penalty_export_{timeutil.now().strftime('%Y%m%d_%H%M')}.json"
    return Response(body, mimetype="application/json", headers={"Content-Disposition": f"attachment; filename={name}"})


@bp.route("/settings/import", methods=["POST"])
def import_():
    file = request.files.get("file")
    if not file or not file.filename:
        flash("Выберите JSON-файл", "error")
        return redirect(url_for("settings.index"))
    try:
        data = json.loads(file.read().decode("utf-8-sig"))
        backup_service.import_data(data)
    except (ValueError, UnicodeDecodeError) as e:
        flash(f"Импорт отклонён, данные не изменены: {e}", "error")
        return redirect(url_for("settings.index"))
    audit_service.log(g.user["username"], "data.import", "system", "import", None, None, f"файл {file.filename[:80]}")
    flash("Данные импортированы (перед этим создана страховочная копия)", "ok")
    return redirect(url_for("settings.index"))


@bp.route("/settings/restore", methods=["POST"])
def restore():
    name = request.form.get("name", "")
    try:
        backup_service.restore(name)
    except ValueError as e:
        flash(f"Восстановление не выполнено: {e}", "error")
    else:
        audit_service.log(g.user["username"], "data.restore", "system", "restore", None, None, name)
        flash(f"Данные восстановлены из {name}", "ok")
    return redirect(url_for("settings.index"))
