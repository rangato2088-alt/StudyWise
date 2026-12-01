
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app import create_app

from app.models.user import User
from app.models.auth_identity import AuthIdentity

from app.services.password_service import hash_password
from app.services.login_service import authenticate_user


@pytest.fixture
def app():

    app = create_app()
    app.config["TESTING"] = True

    with app.app_context():
        yield app


@pytest.fixture
def mock_account(app, monkeypatch):

    user = SimpleNamespace(
        user_id=123,
        email="student@example.com",
        account_status="ACTIVE",
        email_verified_at_utc=datetime.now(timezone.utc)
    )

    identity = SimpleNamespace(
        password_hash=hash_password("StudyWise@Test2026!")
    )

    user_query = Mock()
    user_query.filter_by.return_value.first.return_value = user

    identity_query = Mock()
    identity_query.filter_by.return_value.first.return_value = identity

    monkeypatch.setattr(User, "query", user_query)

    monkeypatch.setattr(
        AuthIdentity,
        "query",
        identity_query
    )

    return user, identity, user_query, identity_query


def test_correct_credentials(mock_account):

    user, _, _, _ = mock_account

    result = authenticate_user(
        "student@example.com",
        "StudyWise@Test2026!"
    )

    assert result is user


def test_incorrect_password(mock_account):

    result = authenticate_user(
        "student@example.com",
        "IncorrectPassword123!"
    )

    assert result is None


def test_nonexistent_account(mock_account):

    _, _, user_query, _ = mock_account

    user_query.filter_by.return_value.first.return_value = None

    result = authenticate_user(
        "unknown@example.com",
        "StudyWise@Test2026!"
    )

    assert result is None


def test_suspended_account(mock_account):

    user, _, _, _ = mock_account

    user.account_status = "SUSPENDED"

    result = authenticate_user(
        "student@example.com",
        "StudyWise@Test2026!"
    )

    assert result is None


def test_closed_account(mock_account):

    user, _, _, _ = mock_account

    user.account_status = "CLOSED"

    result = authenticate_user(
        "student@example.com",
        "StudyWise@Test2026!"
    )

    assert result is None


def test_missing_password_identity(mock_account):

    _, _, _, identity_query = mock_account

    identity_query.filter_by.return_value.first.return_value = None

    result = authenticate_user(
        "student@example.com",
        "StudyWise@Test2026!"
    )

    assert result is None


def test_email_normalisation(mock_account):

    user, _, user_query, _ = mock_account

    result = authenticate_user(
        "  STUDENT@EXAMPLE.COM  ",
        "StudyWise@Test2026!"
    )

    assert result is user

    user_query.filter_by.assert_called_once_with(
        email="student@example.com"
    )


def test_empty_credentials(app):

    assert authenticate_user("", "") is None


def test_excessive_password_length(app):

    assert authenticate_user(
        "student@example.com",
        "A" * 129
    ) is None


def test_unverified_account_credentials(mock_account):

    user, _, _, _ = mock_account

    user.email_verified_at_utc = None

    result = authenticate_user(
        "student@example.com",
        "StudyWise@Test2026!"
    )

    assert result is user
