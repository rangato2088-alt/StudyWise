
from flask import (
    Blueprint,
    render_template,
    request,
    redirect,
    url_for,
    flash,
    g
)

from app.services.session_service import login_required

from app.services.onboarding_service import (
    save_student_preferences,
    get_student_preferences,
    has_personalization_consent
)


onboarding_bp = Blueprint(
    "onboarding",
    __name__,
    url_prefix="/onboarding"
)


@onboarding_bp.route("/", methods=["GET", "POST"])
@login_required
def setup():

    user_id = g.current_user.user_id

    if request.method == "POST":

        timezone_name = request.form.get(
            "timezone_name", ""
        ).strip()

        study_style = request.form.get(
            "study_style", ""
        )

        temporary_trial = (
            request.form.get("temporary_trial") == "yes"
        )

        consent = request.form.get(
            "consent_granted", ""
        )

        if consent not in ("yes", "no"):

            flash(
                "Please select your consent preference.",
                "error"
            )

            return render_onboarding(user_id), 400

        try:

            save_student_preferences(
                user_id=user_id,
                timezone_name=timezone_name,
                study_style=study_style,
                temporary_trial=temporary_trial,
                consent_granted=(consent == "yes")
            )

        except ValueError as error:

            flash(str(error), "error")

            return render_onboarding(user_id), 400

        flash(
            "Your study preferences have been saved.",
            "success"
        )

        return redirect(
            url_for("dashboard.index")
        )

    return render_onboarding(user_id)


def render_onboarding(user_id):

    return render_template(
        "onboarding.html",
        preferences=get_student_preferences(user_id),
        consent_granted=has_personalization_consent(user_id)
    )
