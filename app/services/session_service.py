
from functools import wraps
from datetime import datetime, timezone

from flask import (
    session,
    redirect,
    url_for,
    g
)

from app.extensions import db
from app.models.user import User


SESSION_DURATION_SECONDS = 8 * 60 * 60


# Create an authenticated session

def create_authenticated_session(user):

    if (
        user.account_status != "ACTIVE"
        or user.email_verified_at_utc is None
    ):

        raise ValueError(
            "Account is not eligible for login."
        )

    session.clear()

    session["user_id"] = user.user_id

    session["session_version"] = user.session_version

    session["authenticated_at"] = int(
        datetime.now(timezone.utc).timestamp()
    )

    session.permanent = True


# Clear authenticated session

def clear_authenticated_session():

    session.clear()


# Retrieve and validate the current student

def get_authenticated_user():

    user_id = session.get("user_id")

    authenticated_at = session.get(
        "authenticated_at"
    )

    session_version = session.get(
        "session_version"
    )

    if not user_id:
        return None

    current_time = int(
        datetime.now(timezone.utc).timestamp()
    )

    # Validate session lifetime

    if (
        not isinstance(authenticated_at, int)
        or not (
            0 <= current_time - authenticated_at
            < SESSION_DURATION_SECONDS
        )
    ):

        clear_authenticated_session()

        return None

    # Validate stored session version

    if (
        type(session_version) is not int
        or session_version < 1
    ):

        clear_authenticated_session()

        return None

    # Retrieve student account

    user = db.session.get(User, user_id)

    if (
        user is None
        or user.account_status != "ACTIVE"
        or user.email_verified_at_utc is None
    ):

        clear_authenticated_session()

        return None

    # Reject outdated authenticated sessions

    if session_version != user.session_version:

        clear_authenticated_session()

        return None

    return user


# Protect private student routes

def login_required(view_function):

    @wraps(view_function)
    def protected_view(*args, **kwargs):

        user = get_authenticated_user()

        if user is None:

            return redirect(
                url_for("auth.login")
            )

        g.current_user = user

        return view_function(*args, **kwargs)

    return protected_view
