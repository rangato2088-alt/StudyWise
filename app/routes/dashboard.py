from flask import Blueprint, g, render_template

from app.routes.planning import planning_access_required

from app.services.academic_dashboard_service import (
    get_academic_dashboard
)


dashboard_bp = Blueprint(
    "dashboard",
    __name__,
    url_prefix="/academic-dashboard"
)


@dashboard_bp.get("/")
@planning_access_required
def index():

    dashboard = get_academic_dashboard(
        g.current_user.user_id
    )

    return render_template(
        "dashboard/index.html",
        dashboard=dashboard
    )