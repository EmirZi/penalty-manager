"""Работа со временем с учётом часового пояса из настроек."""
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

DEFAULT_TZ = "Asia/Bishkek"


def get_tz(name=None):
    if name is None:
        from services.storage import store
        name = store.data.get("settings", {}).get("timezone", DEFAULT_TZ)
    for n in (name, DEFAULT_TZ):
        try:
            return ZoneInfo(n)
        except Exception:
            pass
    return timezone(timedelta(hours=6))  # Бишкек, если нет базы tzdata


def now() -> datetime:
    return datetime.now(get_tz())


def today() -> date:
    return now().date()


def iso_now() -> str:
    return now().isoformat(timespec="seconds")


def parse_date(s: str) -> date:
    return date.fromisoformat(s)
