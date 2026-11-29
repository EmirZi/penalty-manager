"""Точка входа: python app.py"""
import hmac
import logging
import os
import secrets
from datetime import datetime, timedelta

from flask import Flask, abort, g, jsonify, redirect, render_template, request, session, url_for

import config
from services import auth_service, backup_service, penalty_service, timeutil
from services.storage import store

log = logging.getLogger("app")
PUBLIC = {"auth.login", "auth.register", "auth.setup", "static"}


def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_hex(16)
    return session["csrf"]


def lan_ips():
    import socket
    ips = set()
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ips.add(s.getsockname()[0])
        s.close()
    except Exception:
        pass
    try:
        ips.update(socket.gethostbyname_ex(socket.gethostname())[2])
    except Exception:
        pass
    return sorted(i for i in ips if not i.startswith("127."))


def create_app(start_scheduler=True):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=os.environ["SECRET_KEY"], PERMANENT_SESSION_LIFETIME=timedelta(days=30),
        SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax", SESSION_COOKIE_SECURE=config.COOKIE_SECURE,
        MAX_CONTENT_LENGTH=10 * 1024 * 1024, JSON_AS_ASCII=False)

    if os.environ.get("BEHIND_PROXY") == "1":  # за Cloudflare Tunnel / nginx
        from werkzeug.middleware.proxy_fix import ProxyFix
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    store.load()
    for w in store.load_warnings:
        log.warning("Проверка целостности: %s", w)
    backup_service.create_backup("startup", skip_if_same=True)

    from routes import admin, auth, dashboard, employees, penalties, settings
    for m in (auth, dashboard, penalties, employees, settings, admin):
        app.register_blueprint(m.bp)

    @app.before_request
    def gate():
        g.user = None
        uid = session.get("uid")
        if uid:
            u = auth_service.get_user(uid)
            if u and u.get("active", True):
                g.user = u
            else:
                session.clear()
        if request.method == "POST":
            sent = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token") or ""
            if not session.get("csrf") or not hmac.compare_digest(session["csrf"], sent):
                abort(400, "Сессия устарела. Обновите страницу и повторите действие.")
        ep = request.endpoint
        if ep is None or ep in PUBLIC:
            return None
        if not auth_service.has_users():
            return redirect(url_for("auth.setup"))
        if not g.user:
            if request.path.startswith(("/api", "/dashboard/")):
                return jsonify(error="auth"), 401
            return redirect(url_for("auth.login", next=request.full_path if request.method == "GET" else None))

    @app.after_request
    def headers(resp):
        resp.headers.update({"X-Frame-Options": "DENY", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "same-origin"})
        return resp

    @app.context_processor
    def inject():
        s = store.data["settings"]
        return dict(user=g.get("user"), system_name=s.get("system_name", "Учёт взысканий"), statuses=config.STATUSES,
                    roles=config.ROLES, penalty_types=config.PENALTY_TYPES, csrf_token=csrf_token,
                    due_count=penalty_service.due_count, today=timeutil.today().isoformat())

    @app.template_filter("d")
    def fmt_date(s):
        return ".".join(reversed(s.split("-"))) if s else "—"

    @app.template_filter("dt")
    def fmt_dt(s):
        try:
            return datetime.fromisoformat(s).strftime("%d.%m.%Y %H:%M")
        except Exception:
            return "—"

    @app.template_filter("copy_text")
    def copy_text(p):
        e = p["employee"]
        return (f"Сотрудник: {e['name']}\nID: {e['game_id']}\nДолжность: {e['rank']}\nОтдел: {e['department']}\n"
                f"Взыскание: {p['type']}\nДата выдачи: {fmt_date(p['issued_date'])}\n"
                f"Отработка до: {fmt_date(p['work_until'])} включительно\nДата обновления: {fmt_date(p['update_date'])}\n"
                f"Статус: {config.STATUSES[p['status']][0]}\nВыдал: {p['issued_by']}\nПричина: {p['reason']}")

    @app.errorhandler(400)
    @app.errorhandler(403)
    @app.errorhandler(404)
    @app.errorhandler(413)
    @app.errorhandler(500)
    def error(e):
        code = getattr(e, "code", 500)
        msg = {403: "Недостаточно прав", 404: "Страница не найдена", 413: "Файл слишком большой"}.get(
            code, getattr(e, "description", None) if code == 400 else "Внутренняя ошибка сервера")
        return render_template("error.html", code=code, message=msg), code

    if start_scheduler:
        from services import scheduler
        scheduler.start()
    return app


if __name__ == "__main__":
    application = create_app()
    print("\n  Сайт запущен. Адреса для входа:")
    print(f"    на этом компьютере:  http://127.0.0.1:{config.PORT}")
    if config.HOST == "0.0.0.0":
        for ip in lan_ips():
            print(f"    для других в сети:   http://{ip}:{config.PORT}")
    print("  Окно не закрывайте.\n")
    try:
        from waitress import serve
    except ImportError:
        application.run(config.HOST, config.PORT)
    else:
        serve(application, host=config.HOST, port=config.PORT, threads=6)
