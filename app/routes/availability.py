
from datetime import date, time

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

from app.routes.planning import (
    planning_access_required,
    get_overview_capacity
)

from app.services.planning_period_service import (
    get_planning_period,
    get_student_today
)

from app.services.availability_service import (
    create_availability_rule,
    get_availability_rules,
    get_availability_rule,
    update_availability_rule,
    set_availability_rule_enabled,
    delete_availability_rule
)

from app.services.availability_occurrence_service import (
    get_planning_capacity
)


availability_bp = Blueprint(
    "availability",
    __name__,
    url_prefix="/availability"
)


WEEKDAYS = {
    1: "Monday",
    2: "Tuesday",
    3: "Wednesday",
    4: "Thursday",
    5: "Friday",
    6: "Saturday",
    7: "Sunday"
}


# ========================================
# GET OWNED PLANNING PERIOD
# ========================================

def get_owned_period_or_404(period_id):

    period = get_planning_period(
        g.current_user.user_id,
        period_id
    )

    if period is None:

        abort(404)

    return period


# ========================================
# GET OWNED AVAILABILITY RULE
# ========================================

def get_owned_rule_or_404(period_id, rule_id):

    rule = get_availability_rule(
        g.current_user.user_id,
        period_id,
        rule_id
    )

    if rule is None:

        abort(404)

    return rule


# ========================================
# READ OPTIONAL DATE
# ========================================

def read_optional_date(field_name):

    value = request.form.get(
        field_name,
        ""
    ).strip()

    if not value:

        return None

    return date.fromisoformat(value)


# ========================================
# READ AVAILABILITY FORM
# ========================================

def read_availability_form(user_id):

    rule_kind = request.form.get(
        "rule_kind",
        ""
    )

    start_local_time = time.fromisoformat(
        request.form.get(
            "start_local_time",
            ""
        )
    )

    end_local_time = time.fromisoformat(
        request.form.get(
            "end_local_time",
            ""
        )
    )

    form_data = {
        "rule_kind": rule_kind,
        "start_local_time": start_local_time,
        "end_local_time": end_local_time,
        "specific_local_date": None,
        "iso_weekday": None,
        "valid_from_date": None,
        "valid_to_date": None
    }

    if rule_kind == "ONE_DATE":

        selected_date = read_optional_date(
            "specific_local_date"
        )

        if (
            selected_date is not None
            and selected_date < get_student_today(user_id)
        ):

            raise ValueError(
                "Availability cannot be added "
                "for a past date."
            )

        form_data["specific_local_date"] = (
            selected_date
        )

    elif rule_kind == "WEEKLY":

        form_data["iso_weekday"] = int(
            request.form.get(
                "iso_weekday",
                ""
            )
        )

        form_data["valid_from_date"] = (
            read_optional_date(
                "valid_from_date"
            )
        )

        form_data["valid_to_date"] = (
            read_optional_date(
                "valid_to_date"
            )
        )

    else:

        raise ValueError(
            "Invalid availability rule type."
        )

    return form_data


# ========================================
# PREPARE EXISTING RULE FORM VALUES
# ========================================

def prepare_rule_form(rule):

    return {
        "rule_kind": rule.rule_kind,

        "iso_weekday": (
            str(rule.iso_weekday)
            if rule.iso_weekday is not None
            else ""
        ),

        "specific_local_date": (
            rule.specific_local_date.isoformat()
            if rule.specific_local_date is not None
            else ""
        ),

        "start_local_time": (
            rule.start_local_time.strftime("%H:%M")
        ),

        "end_local_time": (
            rule.end_local_time.strftime("%H:%M")
        ),

        "valid_from_date": (
            rule.valid_from_date.isoformat()
            if rule.valid_from_date is not None
            else ""
        ),

        "valid_to_date": (
            rule.valid_to_date.isoformat()
            if rule.valid_to_date is not None
            else ""
        )
    }


# ========================================
# VIEW AVAILABILITY MANAGEMENT
# ========================================

@availability_bp.get("/")
@planning_access_required
def workspace_entry():
    from app.routes.planning import open_period_tool
    return open_period_tool("availability")


@availability_bp.get("/<int:period_id>")
@planning_access_required
def index(period_id):

    user_id = g.current_user.user_id

    period = get_owned_period_or_404(
        period_id
    )

    rules = get_availability_rules(
        user_id,
        period_id
    )

    if period.period_status == "CLOSED":

        capacity = get_overview_capacity(
            user_id,
            period
        )

    else:

        capacity = get_planning_capacity(
            user_id,
            period_id,
            remaining_only=True
        )

    return render_template(
        "availability/index.html",
        period=period,
        rules=rules,
        weekdays=WEEKDAYS,
        capacity=capacity,
        student_today=get_student_today(user_id)
    )


# ========================================
# CREATE AVAILABILITY RULE
# ========================================

@availability_bp.post(
    "/<int:period_id>/create"
)
@planning_access_required
def create(period_id):

    user_id = g.current_user.user_id

    get_owned_period_or_404(
        period_id
    )

    try:

        form_data = read_availability_form(
            user_id
        )

        create_availability_rule(
            user_id=user_id,
            period_id=period_id,
            **form_data
        )

        flash(
            "Availability added successfully.",
            "success"
        )

    except ValueError:

        flash(
            "Unable to add availability. "
            "Check your dates, times and "
            "planning period status.",
            "error"
        )

    return redirect(
        url_for(
            "availability.index",
            period_id=period_id
        )
    )


# ========================================
# EDIT EXISTING AVAILABILITY RULE
# ========================================

@availability_bp.route(
    "/<int:period_id>/rules/<int:rule_id>/edit",
    methods=["GET", "POST"]
)
@planning_access_required
def edit(period_id, rule_id):

    user_id = g.current_user.user_id

    period = get_owned_period_or_404(
        period_id
    )

    rule = get_owned_rule_or_404(
        period_id,
        rule_id
    )

    if period.period_status != "DRAFT":

        flash(
            "Only draft availability rules "
            "can currently be edited.",
            "error"
        )

        return redirect(
            url_for(
                "availability.index",
                period_id=period_id
            )
        )

    if request.method == "POST":

        try:

            form_data = read_availability_form(
                user_id
            )

            update_availability_rule(
                user_id=user_id,
                period_id=period_id,
                rule_id=rule_id,
                **form_data
            )

            flash(
                "Availability updated successfully.",
                "success"
            )

            return redirect(
                url_for(
                    "availability.index",
                    period_id=period_id
                )
            )

        except ValueError:

            flash(
                "Unable to update availability. "
                "Check your selected dates and times.",
                "error"
            )

            return render_template(
                "availability/edit.html",
                period=period,
                rule=rule,
                weekdays=WEEKDAYS,
                form_data=request.form,
                student_today=get_student_today(user_id)
            ), 400

    return render_template(
        "availability/edit.html",
        period=period,
        rule=rule,
        weekdays=WEEKDAYS,
        form_data=prepare_rule_form(rule),
        student_today=get_student_today(user_id)
    )


# ========================================
# ENABLE OR DISABLE RULE
# ========================================

@availability_bp.post(
    "/<int:period_id>/rules/"
    "<int:rule_id>/status"
)
@planning_access_required
def update_status(period_id, rule_id):

    user_id = g.current_user.user_id

    get_owned_period_or_404(
        period_id
    )

    status = request.form.get(
        "is_enabled",
        ""
    )

    if status not in {"true", "false"}:

        abort(400)

    is_enabled = status == "true"

    try:

        set_availability_rule_enabled(
            user_id=user_id,
            period_id=period_id,
            rule_id=rule_id,
            is_enabled=is_enabled
        )

        flash(
            "Availability status updated successfully.",
            "success"
        )

    except ValueError:

        flash(
            "Unable to update this availability rule.",
            "error"
        )

    return redirect(
        url_for(
            "availability.index",
            period_id=period_id
        )
    )


# ========================================
# DELETE AVAILABILITY RULE
# ========================================

@availability_bp.post(
    "/<int:period_id>/rules/"
    "<int:rule_id>/delete"
)
@planning_access_required
def delete(period_id, rule_id):

    user_id = g.current_user.user_id

    get_owned_period_or_404(
        period_id
    )

    try:

        delete_availability_rule(
            user_id=user_id,
            period_id=period_id,
            rule_id=rule_id
        )

        flash(
            "Availability deleted successfully.",
            "success"
        )

    except ValueError:

        flash(
            "Unable to delete this availability rule.",
            "error"
        )

    return redirect(
        url_for(
            "availability.index",
            period_id=period_id
        )
    )
