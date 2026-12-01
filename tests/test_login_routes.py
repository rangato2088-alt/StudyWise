
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app import create_app
from app.extensions import limiter, db


@pytest.fixture
def app():

    app = create_app()

    app.config.update(
        TESTING=True,
        WTF_CSRF_ENABLED=False
    )

    with app.app_context():

        limiter.reset()

        yield app

        limiter.reset()


@pytest.fixture
def client(app):

    return app.test_client()


@pytest.fixture
def user():

    return SimpleNamespace(
        user_id=123,
        session_version=1,
        display_name="StudyWise Test Student",
        email="student@example.com",
        account_status="ACTIVE",
        email_verified_at_utc=datetime.now(timezone.utc)
    )


@pytest.fixture
def mock_authentication(monkeypatch, user):

    authentication = Mock(return_value=user)

    monkeypatch.setattr(
        "app.routes.auth.authenticate_user",
        authentication
    )

    monkeypatch.setattr(
        db.session,
        "get",
        lambda *args, **kwargs: user
    )

    monkeypatch.setattr(
        "app.routes.auth.is_onboarding_complete",
        lambda user_id: True
    )

    return authentication


def credentials():

    return {
        "email": "student@example.com",
        "password": "StudyWise@Test2026!"
    }


def test_login_page(client):

    response = client.get("/auth/login")

    assert response.status_code == 200
    assert b"Welcome back." in response.data


def test_missing_credentials(client):

    response = client.post(
        "/auth/login",
        data={}
    )

    assert response.status_code == 400


def test_invalid_credentials(
    client,
    mock_authentication
):

    mock_authentication.return_value = None

    response = client.post(
        "/auth/login",
        data=credentials()
    )

    assert response.status_code == 401

    assert b"Invalid email or password." in response.data

    with client.session_transaction() as session:

        assert "user_id" not in session


def test_successful_login(
    client,
    mock_authentication
):

    response = client.post(
        "/auth/login",
        data=credentials()
    )

    assert response.status_code == 302

    assert response.location.endswith(
        "/academic-dashboard/"
    )

    with client.session_transaction() as session:

        assert session["user_id"] == 123
        assert session["session_version"] == 1
        assert "authenticated_at" in session
        assert session.permanent is True


def test_unverified_user(
    client,
    user,
    mock_authentication
):

    user.email_verified_at_utc = None

    response = client.post(
        "/auth/login",
        data=credentials()
    )

    assert response.status_code == 302

    assert response.location.endswith(
        "/auth/verify-email"
    )

    with client.session_transaction() as session:

        assert session["pending_user_id"] == 123
        assert "pending_started_at" in session
        assert "user_id" not in session


def test_unauthenticated_workspace_access(client):

    response = client.get("/auth/workspace")

    assert response.status_code == 302

    assert response.location.endswith(
        "/auth/login"
    )


def test_legacy_workspace_redirects_to_dashboard(
    client,
    mock_authentication
):

    client.post(
        "/auth/login",
        data=credentials()
    )

    response = client.get("/auth/workspace")

    assert response.status_code == 302
    assert response.location.endswith("/academic-dashboard/")
    assert b"Welcome to StudyWise!" not in response.data


def test_already_authenticated_student(
    client,
    mock_authentication
):

    client.post(
        "/auth/login",
        data=credentials()
    )

    response = client.get("/auth/login")

    assert response.status_code == 302

    assert response.location.endswith(
        "/academic-dashboard/"
    )


def test_suspended_student_workspace_access(
    client,
    user,
    mock_authentication
):

    client.post(
        "/auth/login",
        data=credentials()
    )

    user.account_status = "SUSPENDED"

    response = client.get("/auth/workspace")

    assert response.status_code == 302

    assert response.location.endswith(
        "/auth/login"
    )

    with client.session_transaction() as session:

        assert "user_id" not in session


def test_login_rate_limit(
    client,
    mock_authentication
):

    mock_authentication.return_value = None

    for _ in range(5):

        response = client.post(
            "/auth/login",
            data=credentials()
        )

        assert response.status_code == 401

    response = client.post(
        "/auth/login",
        data=credentials()
    )

    assert response.status_code == 429


def test_login_csrf_protection(app, client):

    app.config["WTF_CSRF_ENABLED"] = True

    response = client.post(
        "/auth/login",
        data=credentials()
    )

    assert response.status_code == 400

    assert b"CSRF" in response.data
