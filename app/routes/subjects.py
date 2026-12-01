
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
    planning_access_required
)

from app.services.subject_service import (
    create_subject,
    get_subjects,
    get_subject,
    update_subject,
    delete_subject
)


subjects_bp = Blueprint(
    "subjects",
    __name__,
    url_prefix="/subjects"
)


# ========================================
# GET OWNED SUBJECT
# ========================================

def get_owned_subject_or_404(subject_id):

    subject = get_subject(
        g.current_user.user_id,
        subject_id
    )

    if subject is None:

        abort(404)

    return subject


# ========================================
# VIEW ALL SUBJECTS
# ========================================

@subjects_bp.get("/")
@planning_access_required
def index():

    user_id = g.current_user.user_id

    subjects = get_subjects(user_id)

    return render_template(
        "subjects/index.html",
        subjects=subjects,
        form_data={}
    )


# ========================================
# CREATE SUBJECT
# ========================================

@subjects_bp.post("/create")
@planning_access_required
def create():

    user_id = g.current_user.user_id

    subject_name = request.form.get(
        "subject_name",
        ""
    )

    try:

        create_subject(
            user_id=user_id,
            subject_name=subject_name
        )

        flash(
            "Subject added successfully.",
            "success"
        )

        return redirect(
            url_for("subjects.index")
        )

    except ValueError as error:

        flash(
            str(error),
            "error"
        )

        return render_template(
            "subjects/index.html",
            subjects=get_subjects(user_id),
            form_data=request.form
        ), 400


# ========================================
# EDIT SUBJECT
# ========================================

@subjects_bp.route(
    "/<int:subject_id>/edit",
    methods=["GET", "POST"]
)
@planning_access_required
def edit(subject_id):

    user_id = g.current_user.user_id

    subject = get_owned_subject_or_404(
        subject_id
    )

    if request.method == "POST":

        subject_name = request.form.get(
            "subject_name",
            ""
        )

        try:

            update_subject(
                user_id=user_id,
                subject_id=subject_id,
                subject_name=subject_name
            )

            flash(
                "Subject updated successfully.",
                "success"
            )

            return redirect(
                url_for("subjects.index")
            )

        except ValueError as error:

            flash(
                str(error),
                "error"
            )

            return render_template(
                "subjects/edit.html",
                subject=subject,
                form_data=request.form
            ), 400

    return render_template(
        "subjects/edit.html",
        subject=subject,
        form_data={
            "subject_name": subject.subject_name
        }
    )


# ========================================
# DELETE SUBJECT
# ========================================

@subjects_bp.post(
    "/<int:subject_id>/delete"
)
@planning_access_required
def delete(subject_id):

    user_id = g.current_user.user_id

    get_owned_subject_or_404(
        subject_id
    )

    try:

        delete_subject(
            user_id=user_id,
            subject_id=subject_id
        )

        flash(
            "Subject deleted successfully.",
            "success"
        )

    except ValueError as error:

        flash(
            str(error),
            "error"
        )

    return redirect(
        url_for("subjects.index")
    )
