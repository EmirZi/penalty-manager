"""Фоновые задачи (работают независимо от открытого браузера)."""
from datetime import datetime

from apscheduler.schedulers.background import BackgroundScheduler

from services import backup_service, notification_service, timeutil
from services.storage import store

scheduler = BackgroundScheduler(
    timezone=timeutil.get_tz("Asia/Bishkek"),
    job_defaults={"coalesce": True, "max_instances": 1, "misfire_grace_time": 3600})


def schedule_backup():
    if scheduler.get_job("backup"):
        scheduler.remove_job("backup")
    s = store.data["settings"]
    if s.get("backup_enabled"):
        scheduler.add_job(backup_service.run_scheduled, "interval", hours=max(1, int(s.get("backup_interval_hours", 6))), id="backup")


def start():
    if scheduler.running:
        return
    # next_run_time=now: при запуске сразу проверяем всё, что должно было уйти, пока сервер был выключен
    scheduler.add_job(notification_service.run_check, "interval", minutes=1, id="check",
                      next_run_time=datetime.now(scheduler.timezone))
    schedule_backup()
    scheduler.start()
