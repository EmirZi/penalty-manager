from flask import Blueprint, render_template

from services import penalty_service as ps

bp = Blueprint("dashboard", __name__)


def _ctx():
    items = ps.all_items()
    return dict(stats=ps.stats(items), attention=ps.attention(items))


@bp.route("/")
def index():
    return render_template("dashboard.html", **_ctx())


@bp.route("/dashboard/partial")
def partial():
    return render_template("_dashboard_body.html", **_ctx())
