
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from app import create_app
from app.extensions import db, limiter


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
def authenticated_client(client, monkeypatch):

    user = SimpleNamespace(
        user_id=123,
        session_version=1,
        display_name="StudyWise Test Student",
        email="student@example.com",
        account_status="ACTIVE",
        email_verified_at_utc=datetime.now(timezone.utc)
    )

    monkeypatch.setattr(
        db.session,
        "get",
        lambda *args, **kwargs: user
    )

    with client.session_transaction() as session:

        session["user_id"] = 123
        session["session_version"] = 1

        session["authenticated_at"] = int(
            datetime.now(timezone.utc).timestamp()
        )

        session.permanent = True

    return client


def test_logout_redirect(authenticated_client):

    response = authenticated_client.post(
        "/auth/logout"
    )

    assert response.status_code == 302

    assert response.location.endswith(
        "/auth/login"
    )


def test_logout_clears_session(authenticated_client):

    authenticated_client.post("/auth/logout")

    with authenticated_client.session_transaction() as session:

        assert "user_id" not in session

        assert "authenticated_at" not in session

        assert session.permanent is False


def test_workspace_blocked_after_logout(
    authenticated_client
):

    authenticated_client.post("/auth/logout")

    response = authenticated_client.get(
        "/auth/workspace"
    )

    assert response.status_code == 302

    assert response.location.endswith(
        "/auth/login"
    )


def test_login_available_after_logout(
    authenticated_client
):

    authenticated_client.post("/auth/logout")

    response = authenticated_client.get(
        "/auth/login"
    )

    assert response.status_code == 200

    assert b"Welcome back." in response.data


def test_logout_success_message(
    authenticated_client
):

    response = authenticated_client.post(
        "/auth/logout",
        follow_redirects=True
    )

    assert response.status_code == 200

    assert (
        b"You have been signed out successfully."
        in response.data
    )


def test_logout_get_request_rejected(
    authenticated_client
):

    response = authenticated_client.get(
        "/auth/logout"
    )

    assert response.status_code == 405

    with authenticated_client.session_transaction() as session:

        assert session["user_id"] == 123


def test_logout_csrf_protection(
    app,
    authenticated_client
):

    app.config["WTF_CSRF_ENABLED"] = True

    response = authenticated_client.post(
        "/auth/logout"
    )

    assert response.status_code == 400

    assert b"CSRF" in response.data

    with authenticated_client.session_transaction() as session:

        assert session["user_id"] == 123


def test_unauthenticated_logout(client):

    response = client.post("/auth/logout")

    assert response.status_code == 302

    assert response.location.endswith(
        "/auth/login"
    )

    with client.session_transaction() as session:

        assert "user_id" not in session
