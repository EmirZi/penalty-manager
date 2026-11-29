"""Пользователи, пароли (bcrypt), защита от подбора, декораторы доступа."""
import re
import time
import uuid
from functools import wraps

import bcrypt
from flask import abort, g

from services import timeutil
from services.storage import store

USERNAME_RE = re.compile(r"^[A-Za-z0-9_.\-]{3,32}$")
_fails = {}  # (ip, login) -> [число, заблокирован_до]
_DUMMY = bcrypt.hashpw(b"dummy", bcrypt.gensalt()).decode()


def hash_password(pw):
    return bcrypt.hashpw(pw.encode("utf-8"), bcrypt.gensalt()).decode()


def verify_password(pw, hashed):
    try:
        return bcrypt.checkpw(pw.encode("utf-8"), hashed.encode("utf-8"))
    except Exception:
        return False


def has_users():
    return bool(store.data["users"])


def get_user(uid):
    return next((u for u in store.data["users"] if u["id"] == uid), None)


def get_by_username(name):
    name = (name or "").strip().lower()
    return next((u for u in store.data["users"] if u["username"].lower() == name), None)


def check_password_rules(pw):
    if len(pw) < 8:
        raise ValueError("Пароль должен быть не короче 8 символов")
    if len(pw.encode("utf-8")) > 72:
        raise ValueError("Пароль слишком длинный (максимум 72 байта)")


def create_user(username, password, role="employee", active=True):
    username = (username or "").strip()
    if not USERNAME_RE.match(username):
        raise ValueError("Логин: 3–32 символа, латиница, цифры, _ . -")
    check_password_rules(password)
    with store.lock:
        if get_by_username(username):
            raise ValueError("Такой логин уже занят")
        user = {"id": uuid.uuid4().hex[:12], "username": username, "password_hash": hash_password(password),
                "role": role, "active": active, "created_at": timeutil.iso_now()}
        store.data["users"].append(user)
        store.save("users")
    return user


def set_password(user, password):
    check_password_rules(password)
    with store.lock:
        user["password_hash"] = hash_password(password)
        store.save("users")


def authenticate(username, password, ip):
    """-> (user | None, ошибка)"""
    key = (ip, (username or "").strip().lower())
    rec = _fails.get(key)
    if rec and rec[0] >= 5 and time.time() < rec[1]:
        return None, "Слишком много попыток. Повторите через несколько минут."
    user = get_by_username(username)
    ok = verify_password(password or "", user["password_hash"] if user else _DUMMY)
    if not (user and ok):
        n = (rec[0] if rec else 0) + 1
        _fails[key] = [n, time.time() + 300]
        return None, "Неверный логин или пароль"
    _fails.pop(key, None)
    if not user.get("active", True):
        return None, "Учётная запись ожидает подтверждения администратором"
    return user, None


def admin_required(f):
    @wraps(f)
    def wrapper(*a, **kw):
        if not g.user or g.user["role"] != "admin":
            abort(403)
        return f(*a, **kw)
    return wrapper
