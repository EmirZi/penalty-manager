from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from config import ROLES
from services import audit_service
from services import auth_service as A
from services.storage import store

bp = Blueprint("admin", __name__)


@bp.before_request
@A.admin_required
def _only_admin():
    return None


def _admins_left_without(user):
    return [u for u in store.data["users"] if u["role"] == "admin" and u.get("active", True) and u["id"] != user["id"]]


@bp.route("/audit")
def audit():
    ok, msg = audit_service.verify()
    return render_template("audit.html", entries=audit_service.recent(300), ok=ok, msg=msg)


@bp.route("/users")
def users():
    return render_template("users.html", users=store.data["users"])


@bp.route("/users/create", methods=["POST"])
def create():
    role = request.form.get("role")
    try:
        if role not in ROLES:
            raise ValueError("Неизвестная роль")
        u = A.create_user(request.form.get("username"), request.form.get("password", ""), role, True)
        audit_service.log(g.user["username"], "user.create", "user", u["id"], None, {"username": u["username"], "role": role})
        flash("Пользователь создан", "ok")
    except ValueError as e:
        flash(str(e), "error")
    return redirect(url_for("admin.users"))


def _target(uid):
    u = A.get_user(uid)
    if not u:
        abort(404)
    return u


@bp.route("/users/<uid>/update", methods=["POST"])
def update(uid):
    u = _target(uid)
    role, active = request.form.get("role", u["role"]), request.form.get("active") == "1"
    if role not in ROLES:
        abort(400)
    if (role != "admin" or not active) and u["role"] == "admin" and not _admins_left_without(u):
        flash("Нельзя лишить прав или отключить последнего администратора", "error")
        return redirect(url_for("admin.users"))
    old, new = {"role": u["role"], "active": u.get("active", True)}, {"role": role, "active": active}
    if old != new:
        with store.lock:
            u.update(new)
            store.save("users")
        audit_service.log(g.user["username"], "user.update", "user", uid, old, new, u["username"])
    flash("Пользователь обновлён", "ok")
    return redirect(url_for("admin.users"))


@bp.route("/users/<uid>/password", methods=["POST"])
def password(uid):
    u = _target(uid)
    try:
        A.set_password(u, request.form.get("password", ""))
    except ValueError as e:
        flash(str(e), "error")
    else:
        audit_service.log(g.user["username"], "user.password", "user", uid, None, None, f"сброс пароля: {u['username']}")
        flash("Пароль изменён", "ok")
    return redirect(url_for("admin.users"))


@bp.route("/users/<uid>/delete", methods=["POST"])
def delete(uid):
    u = _target(uid)
    if u["id"] == g.user["id"]:
        flash("Нельзя удалить собственную учётную запись", "error")
    elif u["role"] == "admin" and not _admins_left_without(u):
        flash("Нельзя удалить последнего администратора", "error")
    else:
        with store.lock:
            store.data["users"].remove(u)
            store.save("users")
        audit_service.log(g.user["username"], "user.delete", "user", uid, {"username": u["username"], "role": u["role"]}, None)
        flash("Пользователь удалён", "ok")
    return redirect(url_for("admin.users"))
