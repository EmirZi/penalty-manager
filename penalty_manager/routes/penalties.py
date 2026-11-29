from flask import (Blueprint, Response, abort, flash, g, jsonify, redirect, render_template, request, url_for)

from services import audit_service
from services import auth_service as A
from services import penalty_service as ps
from services import timeutil

bp = Blueprint("penalties", __name__)


def _back(default):
    n = request.form.get("next", "")
    return n if n.startswith("/") and not n.startswith("//") else default


@bp.route("/penalties")
def list_():
    items = ps.filter_penalties(request.args)
    return render_template("penalties.html", items=items, departments=ps.departments(), f=request.args)


@bp.route("/penalties/export.csv")
def export_csv():
    body = ps.to_csv(ps.filter_penalties(request.args))
    name = f"penalties_{timeutil.today().isoformat()}.csv"
    return Response(body, mimetype="text/csv; charset=utf-8", headers={"Content-Disposition": f"attachment; filename={name}"})


@bp.route("/penalties/new", methods=["GET", "POST"])
def new():
    v = {"issued_date": timeutil.today().isoformat(), "issued_by": g.user["username"]}
    pre = ps.find_employee_by_game_id(request.args.get("game_id", ""))
    if pre:
        v.update(game_id=pre["game_id"], name=pre["name"], rank=pre["rank"], department=pre["department"])
    if request.method == "POST":
        v, errors = ps.clean_form(request.form)
        if not errors:
            try:
                pid = ps.create_penalty(v, g.user["username"])
            except ValueError as e:
                errors = [str(e)]
            else:
                flash("Взыскание добавлено", "ok")
                return redirect(url_for("penalties.detail", pid=pid))
        for e in errors:
            flash(e, "error")
    return render_template("penalty_form.html", v=v, mode="new", departments=ps.departments())


@bp.route("/penalties/<pid>")
def detail(pid):
    item = ps.get_item(pid)
    if not item:
        abort(404)
    return render_template("penalty_detail.html", p=item, history=audit_service.for_entity("penalty", pid))


@bp.route("/penalties/<pid>/edit", methods=["GET", "POST"])
@A.admin_required
def edit(pid):
    item = ps.get_item(pid)
    if not item:
        abort(404)
    v = {**{k: item[k] for k in ps.FIELDS_P}, **{k: item["employee"][k] for k in ps.FIELDS_E}, "game_id": item["employee"]["game_id"]}
    if request.method == "POST":
        form = {**request.form, "game_id": item["employee"]["game_id"]}
        v, errors = ps.clean_form(form)
        if not errors:
            changed = ps.update_penalty(pid, v, g.user["username"])
            flash("Изменения сохранены" if changed else "Изменений нет", "ok")
            return redirect(url_for("penalties.detail", pid=pid))
        for e in errors:
            flash(e, "error")
    return render_template("penalty_form.html", v=v, mode="edit", pid=pid, departments=ps.departments())


@bp.route("/penalties/<pid>/status", methods=["POST"])
@A.admin_required
def set_status(pid):
    try:
        changed = ps.set_status(pid, request.form.get("status", ""), g.user["username"])
        flash("Статус обновлён" if changed else "Статус не изменился", "ok")
    except LookupError:
        abort(404)
    except ValueError as e:
        flash(str(e), "error")
    return redirect(_back(url_for("penalties.detail", pid=pid)))


@bp.route("/penalties/<pid>/delete", methods=["POST"])
@A.admin_required
def delete(pid):
    try:
        ps.delete_penalty(pid, g.user["username"])
        flash("Взыскание удалено (снимок записи сохранён в журнале)", "ok")
    except LookupError:
        abort(404)
    return redirect(url_for("penalties.list_"))


@bp.route("/api/employee/<gid>")
def api_employee(gid):
    e = ps.find_employee_by_game_id(gid)
    return jsonify({k: e[k] for k in ("name", "rank", "department")} if e else {})
