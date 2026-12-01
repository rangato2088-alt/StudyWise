
import re

from datetime import datetime, timezone

from flask import (
    Blueprint,
    render_template,
    request,
    flash,
    session,
    redirect,
    url_for,
    g
)

from app.extensions import limiter, db
from app.models.user import User

from app.services.account_service import (
    register_account,
    resend_verification_email
)

from app.services.email_verification_service import (
    verify_email_otp
)

from app.services.verification_status_service import (
    get_resend_remaining_seconds
)

from app.services.login_service import authenticate_user

from app.services.session_service import (
    create_authenticated_session,
    get_authenticated_user,
    login_required
)

from app.services.password_reset_service import (
    request_password_reset,
    verify_password_reset_otp,
    reset_password
)

from app.services.onboarding_service import (
    is_onboarding_complete
)


auth_bp = Blueprint(
    "auth",
    __name__,
    url_prefix="/auth"
)


# ========================================
# STUDENT REGISTRATION
# ========================================

@auth_bp.route("/register", methods=["GET", "POST"])
@limiter.limit("5 per hour", methods=["POST"])
def register():

    if request.method == "POST":

        display_name = request.form.get(
            "display_name", ""
        ).strip()

        email = request.form.get(
            "email", ""
        ).strip().lower()

        password = request.form.get(
            "password", ""
        )

        confirm_password = request.form.get(
            "confirm_password", ""
        )

        if not all([
            display_name,
            email,
            password,
            confirm_password
        ]):

            flash(
                "Please complete all fields.",
                "error"
            )

            return render_template("register.html"), 400

        if len(display_name) > 160:

            flash("Full name is too long.", "error")

            return render_template("register.html"), 400

        if len(email) > 254:

            flash("Email address is too long.", "error")

            return render_template("register.html"), 400

        if not 12 <= len(password) <= 128:

            flash(
                "Password must contain 12 to 128 characters.",
                "error"
            )

            return render_template("register.html"), 400

        if password != confirm_password:

            flash(
                "Passwords do not match.",
                "error"
            )

            return render_template("register.html"), 400

        try:

            user_id = register_account(
                display_name,
                email,
                password
            )

        except ValueError:

            flash(
                "Unable to create account. Check your "
                "information or use another email address.",
                "error"
            )

            return render_template("register.html"), 400

        session.clear()

        session["pending_user_id"] = user_id

        session["pending_started_at"] = int(
            datetime.now(timezone.utc).timestamp()
        )

        return redirect(
            url_for("auth.verify_email")
        )

    return render_template("register.html")


# ========================================
# EMAIL VERIFICATION SESSION
# ========================================

def clear_pending_session():

    session.pop("pending_user_id", None)
    session.pop("pending_started_at", None)


def get_pending_user():

    user_id = session.get("pending_user_id")

    if not user_id:
        return None

    started_at = session.get("pending_started_at")

    current_time = int(
        datetime.now(timezone.utc).timestamp()
    )

    if (
        not isinstance(started_at, int)
        or not 0 <= current_time - started_at < 1800
    ):

        clear_pending_session()

        flash(
            "Verification session expired.",
            "error"
        )

        return None

    user = db.session.get(User, user_id)

    if (
        user is None
        or user.account_status != "ACTIVE"
        or user.email_verified_at_utc is not None
    ):

        clear_pending_session()

        return None

    return user


def render_verification_page(user_id, email, status=200):

    remaining = get_resend_remaining_seconds(user_id)

    return render_template(
        "verify_email.html",
        email=email,
        resend_remaining=remaining
    ), status


# ========================================
# EMAIL OTP VERIFICATION
# ========================================

@auth_bp.route("/verify-email", methods=["GET", "POST"])
@limiter.limit("10 per minute", methods=["POST"])
def verify_email():

    user = get_pending_user()

    if user is None:

        return redirect(
            url_for("auth.register")
        )

    user_id = user.user_id
    email = user.email

    if request.method == "POST":

        otp = request.form.get(
            "otp", ""
        ).strip()

        if not re.fullmatch(r"[0-9]{6}", otp):

            flash(
                "Enter a valid six-digit verification code.",
                "error"
            )

            return render_verification_page(
                user_id,
                email,
                400
            )

        verified = verify_email_otp(user_id, otp)

        if not verified:

            flash(
                "Invalid or expired verification code. "
                "Please try again or request a new code.",
                "error"
            )

            return render_verification_page(
                user_id,
                email,
                400
            )

        clear_pending_session()

        flash(
            "Email verified successfully. Please log in.",
            "success"
        )

        return redirect(
            url_for("auth.verification_complete")
        )

    return render_verification_page(
        user_id,
        email
    )


@auth_bp.post("/resend-otp")
@limiter.limit("3 per 10 minutes")
def resend_otp():

    user = get_pending_user()

    if user is None:

        return redirect(
            url_for("auth.register")
        )

    try:

        delivered = resend_verification_email(
            user.user_id
        )

    except ValueError:

        flash(
            "Unable to resend the code right now. "
            "Please wait before trying again.",
            "error"
        )

        return redirect(
            url_for("auth.verify_email")
        )

    if delivered:

        flash(
            "A new verification code has been sent.",
            "success"
        )

    else:

        flash(
            "Email delivery failed. Please wait "
            "before requesting another code.",
            "error"
        )

    return redirect(
        url_for("auth.verify_email")
    )


@auth_bp.get("/verification-complete")
def verification_complete():

    return redirect(
        url_for("auth.login")
    )


# ========================================
# STUDENT LOGIN
# ========================================

@auth_bp.route("/login", methods=["GET", "POST"])
@limiter.limit("5 per minute", methods=["POST"])
def login():

    if get_authenticated_user() is not None:

        return redirect(
            url_for("dashboard.index")
        )

    if request.method == "POST":

        email = request.form.get(
            "email", ""
        ).strip().lower()

        password = request.form.get(
            "password", ""
        )

        if not email or not password:

            flash(
                "Please enter your email and password.",
                "error"
            )

            return render_template("login.html"), 400

        user = authenticate_user(email, password)

        if user is None:

            flash(
                "Invalid email or password.",
                "error"
            )

            return render_template("login.html"), 401

        if user.email_verified_at_utc is None:

            user_id = user.user_id

            session.clear()

            session["pending_user_id"] = user_id

            session["pending_started_at"] = int(
                datetime.now(timezone.utc).timestamp()
            )

            flash(
                "Please verify your email address "
                "before signing in.",
                "error"
            )

            return redirect(
                url_for("auth.verify_email")
            )

        create_authenticated_session(user)

        flash(
            "Welcome back to StudyWise!",
            "success"
        )

        return redirect(
            url_for("dashboard.index")
        )

    return render_template("login.html")


# ========================================
# STUDENT WORKSPACE AND ONBOARDING
# ========================================

@auth_bp.get("/workspace")
@login_required
def student_workspace():

    user_id = g.current_user.user_id

    if not is_onboarding_complete(user_id):

        return redirect(
            url_for("onboarding.setup")
        )

    return redirect(url_for("dashboard.index"))


# ========================================
# SECURE LOGOUT
# ========================================

@auth_bp.post("/logout")
def logout():

    session.clear()

    flash(
        "You have been signed out successfully.",
        "success"
    )

    return redirect(
        url_for("auth.login")
    )


# ========================================
# PASSWORD RECOVERY REQUEST
# ========================================

@auth_bp.route("/forgot-password", methods=["GET", "POST"])
@limiter.limit("3 per hour", methods=["POST"])
def forgot_password():

    if request.method == "POST":

        email = request.form.get(
            "email", ""
        ).strip().lower()

        if (
            len(email) > 254
            or not re.fullmatch(
                r"[^@\s]+@[^@\s]+\.[^@\s]+",
                email
            )
        ):

            flash(
                "Enter a valid email address.",
                "error"
            )

            return render_template(
                "forgot_password.html"
            ), 400

        request_password_reset(email)

        session.clear()

        session["reset_email"] = email

        session["reset_started_at"] = int(
            datetime.now(timezone.utc).timestamp()
        )

        flash(
            "If your account is eligible, "
            "a recovery code has been sent.",
            "success"
        )

        return redirect(
            url_for("auth.verify_reset_otp")
        )

    return render_template("forgot_password.html")


# ========================================
# PASSWORD RECOVERY SESSION
# ========================================

def clear_reset_session():

    session.pop("reset_email", None)
    session.pop("reset_started_at", None)
    session.pop("reset_otp_verified", None)


def get_reset_email():

    email = session.get("reset_email")

    started_at = session.get("reset_started_at")

    current_time = int(
        datetime.now(timezone.utc).timestamp()
    )

    if (
        not email
        or type(started_at) is not int
        or not 0 <= current_time - started_at < 900
    ):

        clear_reset_session()

        return None

    return email


# ========================================
# PASSWORD RECOVERY OTP VERIFICATION
# ========================================

@auth_bp.route("/verify-reset-otp", methods=["GET", "POST"])
@limiter.limit("10 per minute", methods=["POST"])
def verify_reset_otp():

    email = get_reset_email()

    if email is None:

        return redirect(
            url_for("auth.forgot_password")
        )

    if request.method == "POST":

        session.pop("reset_otp_verified", None)

        otp = request.form.get(
            "otp", ""
        ).strip()

        if not verify_password_reset_otp(email, otp):

            flash(
                "Invalid or expired recovery code.",
                "error"
            )

            return render_template(
                "verify_reset_otp.html",
                email=email
            ), 400

        session["reset_otp_verified"] = True

        return redirect(
            url_for("auth.reset_password_page")
        )

    return render_template(
        "verify_reset_otp.html",
        email=email
    )


@auth_bp.post("/resend-reset-otp")
@limiter.limit("3 per hour")
def resend_reset_otp():

    email = get_reset_email()

    if email is None:

        return redirect(
            url_for("auth.forgot_password")
        )

    session.pop("reset_otp_verified", None)

    request_password_reset(email)

    flash(
        "If eligible, a new recovery code "
        "will be sent.",
        "success"
    )

    return redirect(
        url_for("auth.verify_reset_otp")
    )


# ========================================
# SECURE PASSWORD REPLACEMENT
# ========================================

@auth_bp.route("/reset-password", methods=["GET", "POST"])
@limiter.limit("10 per minute", methods=["POST"])
def reset_password_page():

    email = get_reset_email()

    if email is None:

        return redirect(
            url_for("auth.forgot_password")
        )

    if session.get("reset_otp_verified") is not True:

        return redirect(
            url_for("auth.verify_reset_otp")
        )

    if request.method == "POST":

        otp = request.form.get(
            "otp", ""
        ).strip()

        password = request.form.get(
            "password", ""
        )

        confirm_password = request.form.get(
            "confirm_password", ""
        )

        if not 12 <= len(password) <= 128:

            flash(
                "Password must contain 12 to 128 characters.",
                "error"
            )

            return render_template(
                "reset_password.html"
            ), 400

        if password != confirm_password:

            flash(
                "Passwords do not match.",
                "error"
            )

            return render_template(
                "reset_password.html"
            ), 400

        if not reset_password(email, otp, password):

            session.pop("reset_otp_verified", None)

            flash(
                "Invalid or expired recovery code. "
                "Please verify again.",
                "error"
            )

            return redirect(
                url_for("auth.verify_reset_otp")
            )

        session.clear()

        flash(
            "Password reset successfully. "
            "Please sign in with your new password.",
            "success"
        )

        return redirect(
            url_for("auth.login")
        )

    return render_template("reset_password.html")
