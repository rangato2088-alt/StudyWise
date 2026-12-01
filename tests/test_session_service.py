
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from flask import session

from app import create_app
from app.extensions import db

from app.services.session_service import (
    create_authenticated_session,
    clear_authenticated_session,
    get_authenticated_user
)


@pytest.fixture
def app():

    app = create_app()
    app.config["TESTING"] = True

    with app.test_request_context():
        yield app


@pytest.fixture
def user(app, monkeypatch):

    account = SimpleNamespace(
        user_id=123,
        session_version=1,
        account_status="ACTIVE",
        email_verified_at_utc=datetime.now(timezone.utc)
    )

    monkeypatch.setattr(
        db.session,
        "get",
        lambda *args, **kwargs: account
    )

    return account


def test_create_authenticated_session(user):

    create_authenticated_session(user)

    assert session["user_id"] == 123
    assert isinstance(session["authenticated_at"], int)
    assert session.permanent is True


def test_previous_session_cleared(user):

    session["pending_user_id"] = 123
    session["pending_started_at"] = 100

    create_authenticated_session(user)

    assert "pending_user_id" not in session
    assert "pending_started_at" not in session


def test_unverified_user_rejected(user):

    user.email_verified_at_utc = None

    with pytest.raises(ValueError):
        create_authenticated_session(user)

    assert "user_id" not in session


def test_suspended_user_rejected(user):

    user.account_status = "SUSPENDED"

    with pytest.raises(ValueError):
        create_authenticated_session(user)

    assert "user_id" not in session


def test_valid_authenticated_session(user):

    create_authenticated_session(user)

    assert get_authenticated_user() is user


def test_missing_authenticated_session(app):

    assert get_authenticated_user() is None


def test_expired_session(user):

    create_authenticated_session(user)

    session["authenticated_at"] -= 28801

    assert get_authenticated_user() is None
    assert "user_id" not in session


def test_future_session_timestamp(user):

    create_authenticated_session(user)

    session["authenticated_at"] += 3600

    assert get_authenticated_user() is None
    assert "user_id" not in session


def test_missing_session_timestamp(user):

    session["user_id"] = 123

    assert get_authenticated_user() is None
    assert "user_id" not in session


def test_account_suspended_after_login(user):

    create_authenticated_session(user)

    user.account_status = "SUSPENDED"

    assert get_authenticated_user() is None
    assert "user_id" not in session


def test_account_deleted_after_login(user, monkeypatch):

    create_authenticated_session(user)

    monkeypatch.setattr(
        db.session,
        "get",
        lambda *args, **kwargs: None
    )

    assert get_authenticated_user() is None
    assert "user_id" not in session


def test_clear_authenticated_session(user):

    create_authenticated_session(user)

    clear_authenticated_session()

    assert len(session) == 0




def test_session_version_stored(user):

    create_authenticated_session(user)

    assert session["session_version"] == 1


def test_matching_session_version(user):

    create_authenticated_session(user)

    assert get_authenticated_user() is user


def test_outdated_session_version(user):

    create_authenticated_session(user)

    user.session_version = 2

    assert get_authenticated_user() is None
    assert "user_id" not in session
    assert "session_version" not in session


def test_missing_session_version(user):

    create_authenticated_session(user)

    session.pop("session_version")

    assert get_authenticated_user() is None
    assert "user_id" not in session


@pytest.mark.parametrize(
    "invalid_version",
    [0, -1, "1", True, None]
)
def test_invalid_session_version(
    user,
    invalid_version
):

    create_authenticated_session(user)

    session["session_version"] = invalid_version

    assert get_authenticated_user() is None
    assert "user_id" not in session


def test_new_session_after_version_change(user):

    user.session_version = 2

    create_authenticated_session(user)

    assert session["session_version"] == 2
    assert get_authenticated_user() is user
