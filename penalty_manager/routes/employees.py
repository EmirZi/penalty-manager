from flask import Blueprint, abort, render_template, request

from services import penalty_service as ps

bp = Blueprint("employees", __name__)


@bp.route("/employees")
def list_():
    q = request.args.get("q", "")
    return render_template("employees.html", employees=ps.employee_overview(q), q=q)


@bp.route("/employees/<eid>")
def detail(eid):
    emp, items = ps.employee_detail(eid)
    if not emp:
        abort(404)
    return render_template("employee_detail.html", emp=emp, items=items,
                           active=[i for i in items if i["status"] == "active"], stats=ps.stats(items))
