"""Резервные копии в JSON, экспорт, импорт и восстановление."""
import copy
import json
import re
from datetime import datetime

from config import BACKUP_DIR, DATA_DIR
from services import timeutil
from services.storage import COLLECTIONS, store, validate_data, write_json_atomic

NAME_RE = re.compile(r"^backup_[A-Za-z0-9_\-]+\.json$")
CORE = ("employees", "penalties", "users", "notification_history", "audit_log")


def export_data():
    with store.lock:
        return copy.deepcopy(store.data)


def list_backups():
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    out = []
    for p in sorted(BACKUP_DIR.glob("backup_*.json"), reverse=True):
        st = p.stat()
        out.append({"name": p.name, "size_kb": max(1, st.st_size // 1024), "mtime": datetime.fromtimestamp(st.st_mtime)})
    return out


def create_backup(reason="auto", skip_if_same=False):
    data = export_data()
    if skip_if_same:
        last = list_backups()
        if last:
            try:
                old = json.loads((BACKUP_DIR / last[0]["name"]).read_text("utf-8"))
                if all(old.get(k) == data.get(k) for k in CORE):
                    return None
            except Exception:
                pass
    name = f"backup_{timeutil.now().strftime('%Y%m%d_%H%M%S')}_{reason}.json"
    write_json_atomic(BACKUP_DIR / name, data)
    with store.lock:
        store.data["settings"]["last_backup"] = timeutil.iso_now()
        store.save("settings")
    _rotate()
    return name


def _rotate():
    keep = int(store.data["settings"].get("backup_keep", 30) or 30)
    autos = [b for b in list_backups() if b["name"].endswith(("_auto.json", "_startup.json"))]
    for b in autos[keep:]:
        try:
            (BACKUP_DIR / b["name"]).unlink()
        except OSError:
            pass


def run_scheduled():
    if store.data["settings"].get("backup_enabled"):
        create_backup("auto", skip_if_same=True)


def _check_importable(data):
    errors = validate_data(data)
    if not errors and not any(u.get("role") == "admin" and u.get("active", True) for u in data["users"]):
        errors.append("В данных нет активного администратора — вход в систему был бы невозможен")
    if errors:
        raise ValueError("; ".join(errors))


def import_data(data):
    """Импорт/восстановление из словаря. Перед заменой делается страховочная копия."""
    _check_importable(data)
    create_backup("pre-import")
    store.replace_all(data)


def restore(name):
    if not NAME_RE.match(name) or not (BACKUP_DIR / name).is_file():
        raise ValueError("Резервная копия не найдена")
    try:
        data = json.loads((BACKUP_DIR / name).read_text("utf-8-sig"))
    except Exception as e:
        raise ValueError(f"Файл копии повреждён: {e}")
    import_data(data)


def restore_to_disk(name_or_latest="latest"):
    """Для manage.py: восстановление без запущенного приложения."""
    files = list_backups()
    if name_or_latest == "latest":
        if not files:
            raise ValueError("Резервных копий нет")
        name = files[0]["name"]
    else:
        name = name_or_latest
    if not NAME_RE.match(name) or not (BACKUP_DIR / name).is_file():
        raise ValueError("Резервная копия не найдена")
    data = json.loads((BACKUP_DIR / name).read_text("utf-8-sig"))
    _check_importable(data)
    for n in COLLECTIONS:
        write_json_atomic(DATA_DIR / f"{n}.json", data.get(n, {} if n == "settings" else []))
    return name
