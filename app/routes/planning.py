
from datetime import date
from functools import wraps

from flask import (
    Blueprint,
    abort,
    flash,
    g,
    redirect,
    render_template,
    request,
    url_for
)

from app.services.session_service import login_required

from app.services.onboarding_service import (
    is_onboarding_complete
)

from app.services.planning_period_service import (
    create_planning_period,
    get_planning_periods,
    get_planning_period,
    get_active_planning_period,
    get_period_days,
    get_student_today,
    update_planning_period
)

from app.services.availability_occurrence_service import (
    get_planning_capacity,
    get_availability_occurrences
)

from app.services.capacity_service import (
    build_capacity_summary
)


planning_bp = Blueprint(
    "planning",
    __name__,
    url_prefix="/planning"
)


# ========================================
# PLANNING ACCESS PROTECTION
# ========================================

def planning_access_required(view_function):

    @wraps(view_function)
    @login_required
    def wrapped_view(*args, **kwargs):

        if not is_onboarding_complete(
            g.current_user.user_id
        ):

            return redirect(
                url_for("onboarding.setup")
            )

        return view_function(*args, **kwargs)

    return wrapped_view


# ========================================
# DIRECT WORKSPACE NAVIGATION
# ========================================

PERIOD_TOOLS = {
    "calendar": ("Open calendar", "schedules.index"),
    "availability": ("Availability", "availability.index"),
    "simulator": ("What-if simulator", "what_if.index"),
}


def select_workspace_period(periods, today):
    """Prefer an active period; never silently choose between ambiguous drafts."""
    open_periods = [p for p in periods if p.period_status in ("ACTIVE", "DRAFT")]
    active = [p for p in open_periods if p.period_status == "ACTIVE"]
    if len(active) == 1:
        return active[0]
    if len(active) > 1:
        return None
    if len(open_periods) == 1:
        return open_periods[0]
    current = [p for p in open_periods if p.start_date <= today <= p.end_date]
    return current[0] if len(current) == 1 else None


def open_period_tool(tool):
    """Called only from authenticated, onboarding-protected GET endpoints."""
    title, endpoint = PERIOD_TOOLS[tool]
    user_id = g.current_user.user_id
    periods = get_planning_periods(user_id)
    selected = select_workspace_period(periods, get_student_today(user_id))
    if selected is not None:
        return redirect(url_for(endpoint, period_id=selected.period_id))
    return render_template(
        "planning/tool_picker.html", tool=tool, title=title, endpoint=endpoint,
        periods=[p for p in periods if p.period_status in ("ACTIVE", "DRAFT")],
        archived=[p for p in periods if p.period_status == "CLOSED"],
    )


# ========================================
# READ PLANNING FORM
# ========================================

def read_period_form():

    start_date = date.fromisoformat(
        request.form.get("start_date", "")
    )

    length_kind = request.form.get(
        "length_kind",
        ""
    )

    allocation_percent = int(
        request.form.get(
            "allocation_percent",
            ""
        )
    )

    custom_end_date = None

    if length_kind == "CUSTOM":

        custom_value = request.form.get(
            "custom_end_date",
            ""
        ).strip()

        original_value = request.form.get(
            "end_date",
            ""
        ).strip()

        if (
            custom_value
            and original_value
            and custom_value != original_value
        ):

            raise ValueError(
                "Conflicting custom end dates."
            )

        end_date_value = (
            custom_value or original_value
        )

        if not end_date_value:

            raise ValueError(
                "A custom end date is required."
            )

        custom_end_date = date.fromisoformat(
            end_date_value
        )

    return {
        "start_date": start_date,
        "length_kind": length_kind,
        "allocation_percent": allocation_percent,
        "custom_end_date": custom_end_date
    }


# ========================================
# PLANNING PERIOD LIST
# ========================================

@planning_bp.get("/")
@planning_access_required
def index():

    user_id = g.current_user.user_id

    periods = get_planning_periods(user_id)

    active_period = get_active_planning_period(
        user_id
    )

    return render_template(
        "planning/index.html",
        periods=periods,
        active_period=active_period
    )


# ========================================
# CREATE PLANNING PERIOD
# ========================================

@planning_bp.route(
    "/create",
    methods=["GET", "POST"]
)
@planning_access_required
def create():

    user_id = g.current_user.user_id

    if request.method == "POST":

        try:

            form_data = read_period_form()

            period = create_planning_period(
                user_id=user_id,
                **form_data
            )

            flash(
                "Planning period created successfully.",
                "success"
            )

            return redirect(
                url_for(
                    "planning.detail",
                    period_id=period.period_id
                )
            )

        except ValueError:

            flash(
                "Please check your planning period "
                "dates and allocation.",
                "error"
            )

            return render_template(
                "planning/form.html",
                period=None,
                form_data=request.form,
                student_today=get_student_today(user_id)
            ), 400

    return render_template(
        "planning/form.html",
        period=None,
        form_data={},
        student_today=get_student_today(user_id)
    )


# ========================================
# GET PLANNING OVERVIEW CAPACITY
# ========================================

def get_overview_capacity(user_id, period):

    if period.period_status == "CLOSED":

        occurrences = get_availability_occurrences(
            user_id,
            period.period_id
        )

        intervals = [
            (
                occurrence.start_at_utc,
                occurrence.end_at_utc
            )
            for occurrence in occurrences
        ]

        capacity = build_capacity_summary(
            intervals=intervals,
            allocation_percent=period.allocation_percent,
            remaining_only=False
        )

        capacity["availability_configured"] = (
            bool(intervals)
        )

        return capacity

    return get_planning_capacity(
        user_id,
        period.period_id,
        remaining_only=True
    )


# ========================================
# PLANNING PERIOD OVERVIEW
# ========================================

@planning_bp.get("/<int:period_id>")
@planning_access_required
def detail(period_id):

    user_id = g.current_user.user_id

    period = get_planning_period(
        user_id,
        period_id
    )

    if period is None:

        abort(404)

    capacity = get_overview_capacity(
        user_id,
        period
    )

    return render_template(
        "planning/detail.html",
        period=period,
        period_days=get_period_days(period),
        capacity=capacity
    )


# ========================================
# EDIT PLANNING PERIOD
# ========================================

@planning_bp.route(
    "/<int:period_id>/edit",
    methods=["GET", "POST"]
)
@planning_access_required
def edit(period_id):

    user_id = g.current_user.user_id

    period = get_planning_period(
        user_id,
        period_id
    )

    if period is None:

        abort(404)

    if period.period_status != "DRAFT":

        flash(
            "Only draft planning periods can be edited.",
            "error"
        )

        return redirect(
            url_for(
                "planning.detail",
                period_id=period_id
            )
        )

    if request.method == "POST":

        try:

            form_data = read_period_form()

            update_planning_period(
                user_id=user_id,
                period_id=period_id,
                **form_data
            )

            flash(
                "Planning period updated successfully.",
                "success"
            )

            return redirect(
                url_for(
                    "planning.detail",
                    period_id=period_id
                )
            )

        except ValueError as error:

            if str(error).startswith(
                "Existing availability is incompatible"
            ):

                message = str(error)

            else:

                message = (
                    "Please check your planning period "
                    "dates and allocation."
                )

            flash(message, "error")

            return render_template(
                "planning/form.html",
                period=period,
                form_data=request.form,
                student_today=get_student_today(user_id)
            ), 400

    return render_template(
        "planning/form.html",
        period=period,
        form_data={},
        student_today=get_student_today(user_id)
    )
