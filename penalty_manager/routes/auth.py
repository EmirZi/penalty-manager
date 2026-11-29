from flask import Blueprint, flash, redirect, render_template, request, session, url_for

from services import audit_service
from services import auth_service as A

bp = Blueprint("auth", __name__)


def _safe_next(n):
    return n if n and n.startswith("/") and not n.startswith("//") and "\\" not in n else url_for("dashboard.index")


def _login(user):
    session.clear()
    session.permanent = True
    session["uid"] = user["id"]


@bp.route("/setup", methods=["GET", "POST"])
def setup():
    """Первоначальная настройка: создание первого администратора (только пока нет пользователей)."""
    if A.has_users():
        return redirect(url_for("auth.login"))
    if request.method == "POST":
        login, pw = request.form.get("username", "").strip(), request.form.get("password", "")
        try:
            if pw != request.form.get("password2", ""):
                raise ValueError("Пароли не совпадают")
            user = A.create_user(login, pw, "admin", True)
        except ValueError as e:
            flash(str(e), "error")
        else:
            audit_service.log(login, "user.create", "user", user["id"], None, {"username": login, "role": "admin"}, "первоначальная настройка")
            _login(user)
            flash("Администратор создан. Добро пожаловать!", "ok")
            return redirect(url_for("dashboard.index"))
    return render_template("setup.html")


@bp.route("/login", methods=["GET", "POST"])
def login():
    if not A.has_users():
        return redirect(url_for("auth.setup"))
    if request.method == "POST":
        user, err = A.authenticate(request.form.get("username"), request.form.get("password"), request.remote_addr)
        if user:
            _login(user)
            return redirect(_safe_next(request.args.get("next")))
        flash(err, "error")
    return render_template("login.html")


@bp.route("/register", methods=["GET", "POST"])
def register():
    if not A.has_users():
        return redirect(url_for("auth.setup"))
    if request.method == "POST":
        login, pw = request.form.get("username", "").strip(), request.form.get("password", "")
        try:
            if pw != request.form.get("password2", ""):
                raise ValueError("Пароли не совпадают")
            user = A.create_user(login, pw, "employee", active=False)  # активирует администратор
        except ValueError as e:
            flash(str(e), "error")
        else:
            audit_service.log(login, "user.register", "user", user["id"], None, {"username": login, "role": "employee"}, "ожидает подтверждения")
            flash("Заявка отправлена. Войти можно после подтверждения администратором.", "ok")
            return redirect(url_for("auth.login"))
    return render_template("register.html")


@bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("auth.login"))
