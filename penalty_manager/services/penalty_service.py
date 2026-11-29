"""Бизнес-логика взысканий: валидация, расчёт сроков, CRUD, фильтры, статистика, CSV."""
import csv
import io
import re
import uuid
from datetime import time, timedelta

from config import PENALTY_TYPES, STATUSES
from services import audit_service, timeutil
from services.storage import store

FIELDS_P = ("type", "issued_date", "work_until", "issued_by", "reason", "comment")
FIELDS_E = ("name", "rank", "department")
GID_RE = re.compile(r"^[\w\-.#]{1,32}$")
LIMITS = {"name": 100, "game_id": 32, "rank": 64, "department": 64, "issued_by": 100, "reason": 1000, "comment": 2000}
LABELS = {"name": "Имя и фамилия", "game_id": "ID", "rank": "Должность", "department": "Отдел", "type": "Тип взыскания",
          "issued_date": "Дата выдачи", "work_until": "Дата окончания отработки", "issued_by": "Кто выдал", "reason": "Причина"}
REQUIRED = ("name", "game_id", "rank", "department", "type", "issued_date", "work_until", "issued_by", "reason")


def _uid():
    return uuid.uuid4().hex[:12]


def fresh_notification():
    return {"sent": False, "sent_at": None, "attempts": 0, "last_error": None, "next_attempt_at": None}


# ---------- сроки ----------
def update_date(p):
    """Отработка включительна -> обновлять нужно на следующий день."""
    return timeutil.parse_date(p["work_until"]) + timedelta(days=1)


def notify_time():
    try:
        h, m = store.data["settings"].get("notify_time", "09:00").split(":")
        return time(int(h), int(m))
    except Exception:
        return time(9, 0)


def needs_update(p, at=None):
    at = at or timeutil.now()
    return p["status"] == "active" and at.date() >= update_date(p)


def notification_due(p, at=None):
    """Пора слать в Discord: дата обновления наступила (и в этот день — не раньше заданного времени)."""
    at = at or timeutil.now()
    if p["status"] != "active":
        return False
    ud = update_date(p)
    if at.date() > ud:
        return True
    return at.date() == ud and at.time().replace(tzinfo=None) >= notify_time()


def decorate(p, emp=None):
    d = dict(p)
    d["employee"] = emp or {"name": "—", "game_id": "—", "rank": "", "department": ""}
    ud = update_date(p)
    delta = (ud - timeutil.today()).days
    d["update_date"] = ud.isoformat()
    d["days_to_update"] = delta
    state, label = "none", ""
    if p["status"] == "active":
        if delta < 0:
            state, label = "overdue", f"Просрочено {-delta} дн."
        elif delta == 0:
            state, label = "today", "Нужно обновить"
        else:
            state, label = ("soon" if delta <= 3 else "ok"), f"Обновление через {delta} дн."
    d["state"], d["label"] = state, label
    d["needs_update"] = state in ("overdue", "today")
    return d


# ---------- валидация ----------
def clean_form(form):
    d = {k: (form.get(k) or "").strip() for k in LIMITS}
    for k in ("type", "issued_date", "work_until"):
        d[k] = (form.get(k) or "").strip()
    errors = []
    for k in REQUIRED:
        if not d[k]:
            errors.append(f"Заполните поле «{LABELS[k]}»")
    for k, lim in LIMITS.items():
        if len(d[k]) > lim:
            errors.append(f"Поле «{LABELS.get(k, 'Комментарий')}» длиннее {lim} символов")
    if d["game_id"] and not GID_RE.match(d["game_id"]):
        errors.append("ID: допустимы буквы, цифры и символы - _ . #")
    if d["type"] and d["type"] not in PENALTY_TYPES:
        errors.append("Выберите тип взыскания из списка")
    dates = {}
    for k in ("issued_date", "work_until"):
        if d[k]:
            try:
                dt = timeutil.parse_date(d[k])
                if not 2000 <= dt.year <= 2100:
                    raise ValueError
                dates[k] = dt
            except ValueError:
                errors.append(f"Некорректная дата: «{LABELS[k]}»")
    if len(dates) == 2 and dates["work_until"] < dates["issued_date"]:
        errors.append("Окончание отработки не может быть раньше даты выдачи")
    return d, errors


# ---------- поиск ----------
def _find(pid):
    return next((p for p in store.data["penalties"] if p["id"] == pid), None)


def _find_emp(eid):
    return next((e for e in store.data["employees"] if e["id"] == eid), None)


def find_employee_by_game_id(gid):
    gid = (gid or "").strip().lower()
    return next((e for e in store.data["employees"] if str(e["game_id"]).lower() == gid), None)


# ---------- операции ----------
def create_penalty(d, user):
    with store.lock:
        emp = find_employee_by_game_id(d["game_id"])
        if emp:
            dup = any(p["employee_id"] == emp["id"] and p["type"] == d["type"] and p["issued_date"] == d["issued_date"]
                      and p["work_until"] == d["work_until"] and p["status"] != "annulled" for p in store.data["penalties"])
            if dup:
                raise ValueError("Такое взыскание уже зарегистрировано (тот же сотрудник, тип и даты)")
            changes_old, changes_new = {}, {}
            for k in FIELDS_E:
                if emp.get(k) != d[k]:
                    changes_old[k], changes_new[k] = emp.get(k), d[k]
                    emp[k] = d[k]
            if changes_new:
                audit_service.log(user, "employee.update", "employee", emp["id"], changes_old, changes_new, "обновлено при добавлении взыскания")
        else:
            emp = {"id": _uid(), "game_id": d["game_id"], "name": d["name"], "rank": d["rank"],
                   "department": d["department"], "created_at": timeutil.iso_now()}
            store.data["employees"].append(emp)
            audit_service.log(user, "employee.create", "employee", emp["id"], None, {k: emp[k] for k in ("game_id",) + FIELDS_E})
        now = timeutil.iso_now()
        p = {"id": _uid(), "employee_id": emp["id"], **{k: d[k] for k in FIELDS_P},
             "status": "active", "status_changed_at": now,
             "status_history": [{"at": now, "by": user, "from": None, "to": "active"}],
             "created_at": now, "created_by": user, "updated_at": None, "notification": fresh_notification()}
        store.data["penalties"].append(p)
        store.save("employees", "penalties")
        audit_service.log(user, "penalty.create", "penalty", p["id"], None, {k: p[k] for k in FIELDS_P} | {"employee": emp["name"], "game_id": emp["game_id"]})
        return p["id"]


def update_penalty(pid, d, user):
    with store.lock:
        p = _find(pid)
        if not p:
            raise LookupError("Взыскание не найдено")
        emp = _find_emp(p["employee_id"])
        old, new = {}, {}
        for k in FIELDS_P:
            if p.get(k) != d[k]:
                old[k], new[k] = p.get(k), d[k]
                p[k] = d[k]
        for k in FIELDS_E:
            if emp.get(k) != d[k]:
                old[k], new[k] = emp.get(k), d[k]
                emp[k] = d[k]
        if not new:
            return False
        if "work_until" in new:
            p["notification"] = fresh_notification()  # срок изменён — уведомление актуально заново
        p["updated_at"] = timeutil.iso_now()
        store.save("penalties", "employees")
        audit_service.log(user, "penalty.update", "penalty", pid, old, new)
        return True


def set_status(pid, status, user):
    if status not in STATUSES:
        raise ValueError("Неизвестный статус")
    with store.lock:
        p = _find(pid)
        if not p:
            raise LookupError("Взыскание не найдено")
        if p["status"] == status:
            return False
        old = p["status"]
        now = timeutil.iso_now()
        p["status"], p["status_changed_at"] = status, now
        p["status_history"].append({"at": now, "by": user, "from": old, "to": status})
        store.save("penalties")
        audit_service.log(user, "penalty.status", "penalty", pid, {"status": old}, {"status": status})
        return True


def delete_penalty(pid, user):
    with store.lock:
        p = _find(pid)
        if not p:
            raise LookupError("Взыскание не найдено")
        emp = _find_emp(p["employee_id"]) or {}
        snap = {k: p[k] for k in FIELDS_P} | {"status": p["status"], "employee": emp.get("name"), "game_id": emp.get("game_id")}
        store.data["penalties"].remove(p)
        store.save("penalties")
        audit_service.log(user, "penalty.delete", "penalty", pid, snap, None)


# ---------- выборки ----------
def all_items():
    with store.lock:
        m = {e["id"]: e for e in store.data["employees"]}
        return [decorate(p, m.get(p["employee_id"])) for p in store.data["penalties"]]


def get_item(pid):
    with store.lock:
        p = _find(pid)
        return decorate(p, _find_emp(p["employee_id"])) if p else None


def departments():
    return sorted({e["department"] for e in store.data["employees"] if e.get("department")})


def filter_penalties(args):
    items = all_items()
    q = (args.get("q") or "").strip().lower()
    if q:
        items = [i for i in items if q in i["employee"]["name"].lower() or q in str(i["employee"]["game_id"]).lower()]
    if args.get("type"):
        items = [i for i in items if i["type"] == args["type"]]
    if args.get("status"):
        items = [i for i in items if i["status"] == args["status"]]
    if args.get("dept"):
        items = [i for i in items if i["employee"]["department"] == args["dept"]]
    flt = args.get("flt")
    if flt == "due":
        items = [i for i in items if i["needs_update"]]
    elif flt in ("today", "overdue"):
        items = [i for i in items if i["state"] == flt]
    sort = args.get("sort", "issued_desc")
    key = (lambda i: i["update_date"]) if sort.startswith("update") else (lambda i: i["issued_date"])
    items.sort(key=key, reverse=sort.endswith("desc"))
    return items


def stats(items=None):
    items = items if items is not None else all_items()
    c = lambda st: sum(1 for i in items if i["status"] == st)
    return {"total": len(items), "active": c("active"), "today": sum(1 for i in items if i["state"] == "today"),
            "overdue": sum(1 for i in items if i["state"] == "overdue"), "worked": c("worked"), "appealed": c("appealed"),
            "prosecutor": c("prosecutor"), "annulled": c("annulled"),
            "fired_employees": len({i["employee_id"] for i in items if i["status"] == "fired"})}


def attention(items=None, limit=30):
    items = items if items is not None else all_items()
    res = [i for i in items if i["state"] in ("overdue", "today", "soon")]
    res.sort(key=lambda i: i["update_date"])
    return res[:limit]


def due_count():
    return sum(1 for i in all_items() if i["needs_update"])


def employee_overview(q=""):
    items = all_items()
    q = q.strip().lower()
    out = []
    with store.lock:
        for e in store.data["employees"]:
            if q and q not in e["name"].lower() and q not in str(e["game_id"]).lower():
                continue
            mine = [i for i in items if i["employee_id"] == e["id"]]
            out.append({**e, "total": len(mine), "active": sum(1 for i in mine if i["status"] == "active"),
                        "due": sum(1 for i in mine if i["needs_update"])})
    return sorted(out, key=lambda e: e["name"].lower())


def employee_detail(eid):
    with store.lock:
        emp = _find_emp(eid)
    if not emp:
        return None, []
    items = sorted((i for i in all_items() if i["employee_id"] == eid), key=lambda i: i["issued_date"], reverse=True)
    return emp, items


def _safe(v):
    v = "" if v is None else str(v)
    return "'" + v if v[:1] in ("=", "+", "-", "@") else v  # защита от CSV-инъекций


def to_csv(items):
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["Имя", "ID", "Должность", "Отдел", "Тип", "Дата выдачи", "Отработка до", "Дата обновления", "Статус", "Выдал", "Причина", "Комментарий"])
    f = lambda s: ".".join(reversed(s.split("-")))
    for i in items:
        e = i["employee"]
        w.writerow([_safe(x) for x in (e["name"], e["game_id"], e["rank"], e["department"], i["type"], f(i["issued_date"]),
                                       f(i["work_until"]), f(i["update_date"]), STATUSES[i["status"]][0], i["issued_by"], i["reason"], i["comment"])])
    return "\ufeff" + buf.getvalue()
