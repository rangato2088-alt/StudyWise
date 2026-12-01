
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from app import create_app
from app.extensions import db


@pytest.fixture
def client():

    app = create_app()
    app.config["TESTING"] = True

    with app.test_client() as client:
        yield client


def set_pending_user(client, age_seconds=0):

    with client.session_transaction() as session:

        session["pending_user_id"] = 123

        session["pending_started_at"] = int(
            datetime.now(timezone.utc).timestamp()
        ) - age_seconds


def test_verification_without_session(client):

    response = client.get("/auth/verify-email")

    assert response.status_code == 302
    assert response.location == "/auth/register"


def test_verification_missing_user(client, monkeypatch):

    set_pending_user(client)

    monkeypatch.setattr(
        db.session,
        "get",
        lambda *args, **kwargs: None
    )

    response = client.get("/auth/verify-email")

    assert response.status_code == 302
    assert response.location == "/auth/register"

    with client.session_transaction() as session:

        assert "pending_user_id" not in session
        assert "pending_started_at" not in session


def test_verification_suspended_user(client, monkeypatch):

    set_pending_user(client)

    user = SimpleNamespace(
        account_status="SUSPENDED",
        email_verified_at_utc=None
    )

    monkeypatch.setattr(
        db.session,
        "get",
        lambda *args, **kwargs: user
    )

    response = client.get("/auth/verify-email")

    assert response.status_code == 302
    assert response.location == "/auth/register"


def test_verification_already_verified(client, monkeypatch):

    set_pending_user(client)

    user = SimpleNamespace(
        account_status="ACTIVE",
        email_verified_at_utc="verified"
    )

    monkeypatch.setattr(
        db.session,
        "get",
        lambda *args, **kwargs: user
    )

    response = client.get("/auth/verify-email")

    assert response.status_code == 302
    assert response.location == "/auth/register"



def test_verification_valid_pending_user(client, monkeypatch):

    set_pending_user(client)

    user = SimpleNamespace(
        user_id=123,
        account_status="ACTIVE",
        email_verified_at_utc=None,
        email="student@example.com"
    )

    monkeypatch.setattr(
        db.session,
        "get",
        lambda *args, **kwargs: user
    )

    monkeypatch.setattr(
        "app.routes.auth.get_resend_remaining_seconds",
        lambda user_id: 45
    )

    response = client.get("/auth/verify-email")

    assert response.status_code == 200

    assert b"Check your inbox" in response.data

    assert b"student@example.com" in response.data

    assert b'data-remaining="45"' in response.data



def test_verification_expired_session(client):

    set_pending_user(client, age_seconds=1801)

    response = client.get("/auth/verify-email")

    assert response.status_code == 302
    assert response.location == "/auth/register"

    with client.session_transaction() as session:

        assert "pending_user_id" not in session
        assert "pending_started_at" not in session


def test_verification_missing_timestamp(client):

    with client.session_transaction() as session:
        session["pending_user_id"] = 123

    response = client.get("/auth/verify-email")

    assert response.status_code == 302
    assert response.location == "/auth/register"


def test_verification_future_timestamp(client):

    set_pending_user(client, age_seconds=-3600)

    response = client.get("/auth/verify-email")

    assert response.status_code == 302
    assert response.location == "/auth/register"
