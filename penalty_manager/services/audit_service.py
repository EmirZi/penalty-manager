"""Журнал действий. Записи только добавляются; цепочка SHA-256 выявляет скрытые правки."""
import hashlib
import json
import uuid

from services import timeutil
from services.storage import store


def _digest(entry):
    body = {k: v for k, v in entry.items() if k != "hash"}
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def log(user, action, entity, entity_id, old=None, new=None, note=""):
    with store.lock:
        entries = store.data["audit_log"]
        entry = {
            "id": uuid.uuid4().hex[:12], "ts": timeutil.iso_now(), "user": user,
            "action": action, "entity": entity, "entity_id": entity_id,
            "old": old, "new": new, "note": note,
            "prev_hash": entries[-1].get("hash", "") if entries else "",
        }
        entry["hash"] = _digest(entry)
        entries.append(entry)
        store.save("audit_log")


def recent(limit=300):
    with store.lock:
        return list(reversed(store.data["audit_log"][-limit:]))


def for_entity(entity, entity_id):
    with store.lock:
        return [e for e in reversed(store.data["audit_log"]) if e["entity"] == entity and e["entity_id"] == entity_id]


def verify():
    """(ok, сообщение)"""
    with store.lock:
        prev = ""
        for i, e in enumerate(store.data["audit_log"]):
            if e.get("prev_hash", "") != prev or e.get("hash") != _digest(e):
                return False, f"Нарушена целостность журнала на записи №{i + 1}"
            prev = e["hash"]
    return True, "Целостность журнала подтверждена"
