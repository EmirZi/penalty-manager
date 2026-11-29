"""JSON-хранилище: атомарная запись, проверка целостности, защита от затирания данных."""
import copy
import json
import logging
import os
import threading
from datetime import date
from pathlib import Path

from config import BACKUP_DIR, DATA_DIR, PENALTY_TYPES, ROLES, STATUSES

log = logging.getLogger("storage")

COLLECTIONS = {
    "employees": list,
    "penalties": list,
    "users": list,
    "settings": dict,
    "notification_history": list,
    "audit_log": list,
}

DEFAULT_SETTINGS = {
    "system_name": "Учёт взысканий",
    "discord_enabled": False,
    "notify_time": "09:00",          # не раньше этого времени в день обновления
    "timezone": "Asia/Bishkek",
    "backup_enabled": True,
    "backup_interval_hours": 6,
    "backup_keep": 30,
    "last_check": None,
    "last_check_result": "",
    "last_backup": None,
}


def default_for(name):
    return dict(DEFAULT_SETTINGS) if name == "settings" else COLLECTIONS[name]()


def write_json_atomic(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)  # старый файл остаётся целым до успешной записи нового


def validate_data(data):
    """Возвращает список ошибок структуры (пустой — всё в порядке)."""
    if not isinstance(data, dict):
        return ["Корень файла должен быть JSON-объектом"]
    errors = []
    for name, typ in COLLECTIONS.items():
        if name not in data:
            if name not in ("audit_log", "notification_history"):
                errors.append(f"Нет раздела «{name}»")
        elif not isinstance(data[name], typ):
            errors.append(f"Раздел «{name}» имеет неверный тип")
    if errors:
        return errors
    emp_ids, gids = set(), set()
    for e in data["employees"]:
        if not isinstance(e, dict) or not all(e.get(k) for k in ("id", "game_id", "name")):
            errors.append("Некорректная запись сотрудника")
            continue
        if e["id"] in emp_ids:
            errors.append(f"Повторяющийся id сотрудника: {e['id']}")
        if str(e["game_id"]).lower() in gids:
            errors.append(f"Повторяющийся игровой ID: {e['game_id']}")
        emp_ids.add(e["id"])
        gids.add(str(e["game_id"]).lower())
    ids = set()
    for p in data["penalties"]:
        if not isinstance(p, dict) or not all(p.get(k) for k in ("id", "employee_id", "type", "issued_date", "work_until", "status")):
            errors.append("Некорректная запись взыскания")
            continue
        if p["id"] in ids:
            errors.append(f"Повторяющийся id взыскания: {p['id']}")
        ids.add(p["id"])
        if p["employee_id"] not in emp_ids:
            errors.append(f"Взыскание {p['id']}: сотрудник не найден")
        if p["status"] not in STATUSES:
            errors.append(f"Взыскание {p['id']}: неизвестный статус «{p['status']}»")
        if p["type"] not in PENALTY_TYPES:
            errors.append(f"Взыскание {p['id']}: неизвестный тип «{p['type']}»")
        try:
            date.fromisoformat(p["issued_date"])
            date.fromisoformat(p["work_until"])
        except Exception:
            errors.append(f"Взыскание {p['id']}: некорректная дата")
    names = set()
    for u in data["users"]:
        if not isinstance(u, dict) or not all(u.get(k) for k in ("id", "username", "password_hash")) or u.get("role") not in ROLES:
            errors.append("Некорректная запись пользователя")
            continue
        if u["username"].lower() in names:
            errors.append(f"Повторяющийся логин: {u['username']}")
        names.add(u["username"].lower())
    return errors[:20]


class Store:
    def __init__(self):
        self.lock = threading.RLock()
        self.data = {}
        self.load_warnings = []

    @staticmethod
    def _path(name):
        return DATA_DIR / f"{name}.json"

    def load(self):
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        with self.lock:
            new, missing = {}, []
            for name, typ in COLLECTIONS.items():
                p = self._path(name)
                if not p.exists():
                    new[name] = default_for(name)
                    missing.append(name)
                    continue
                try:
                    obj = json.loads(p.read_text("utf-8-sig"))
                    if not isinstance(obj, typ):
                        raise ValueError("неверный тип данных")
                except Exception as e:
                    # Никогда не затираем повреждённый файл пустым — останавливаемся.
                    raise RuntimeError(
                        f"Файл {p} повреждён или пуст ({e}). Данные НЕ изменены. "
                        "Исправьте файл вручную или восстановите: python manage.py restore latest"
                    ) from e
                new[name] = obj
            for k, v in DEFAULT_SETTINGS.items():
                new["settings"].setdefault(k, v)
            self.data = new
            self.normalize()
            for name in missing:
                self._write(name)
            self.load_warnings = validate_data(self.data)

    def normalize(self):
        for p in self.data["penalties"]:
            p.setdefault("comment", "")
            p.setdefault("status_history", [])
            n = p.setdefault("notification", {})
            for k, v in (("sent", False), ("sent_at", None), ("attempts", 0), ("last_error", None), ("next_attempt_at", None)):
                n.setdefault(k, v)

    def _write(self, name):
        write_json_atomic(self._path(name), self.data[name])

    def save(self, *names):
        with self.lock:
            for n in names:
                self._write(n)

    def replace_all(self, data):
        with self.lock:
            new = {n: copy.deepcopy(data.get(n, default_for(n))) for n in COLLECTIONS}
            for k, v in DEFAULT_SETTINGS.items():
                new["settings"].setdefault(k, v)
            self.data = new
            self.normalize()
            self.save(*COLLECTIONS)


store = Store()
