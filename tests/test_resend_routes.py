
import re

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app import create_app
from app.extensions import db


@pytest.fixture
def client():

    app = create_app()
    app.config["TESTING"] = True

    with app.test_client() as client:
        yield client


@pytest.fixture
def pending_user(client, monkeypatch):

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

    with client.session_transaction() as session:

        session["pending_user_id"] = 123

        session["pending_started_at"] = int(
            datetime.now(timezone.utc).timestamp()
        )

    return user


@pytest.fixture
def mock_resend(monkeypatch):

    service = Mock(return_value=True)

    monkeypatch.setattr(
        "app.routes.auth.resend_verification_email",
        service
    )

    return service


def get_csrf_token(client):

    response = client.get("/auth/register")

    html = response.get_data(as_text=True)

    match = re.search(
        r'name="csrf_token"\s+value="([^"]+)"',
        html
    )

    assert match is not None

    return match.group(1)


def test_successful_resend(
    client, pending_user, mock_resend
):

    response = client.post(
        "/auth/resend-otp",
        data={"csrf_token": get_csrf_token(client)},
        follow_redirects=True
    )

    assert response.status_code == 200

    assert (
        b"A new verification code has been sent."
        in response.data
    )

    mock_resend.assert_called_once_with(123)


def test_resend_email_delivery_failure(
    client, pending_user, mock_resend
):

    mock_resend.return_value = False

    response = client.post(
        "/auth/resend-otp",
        data={"csrf_token": get_csrf_token(client)},
        follow_redirects=True
    )

    assert response.status_code == 200
    assert b"Email delivery failed." in response.data


def test_resend_cooldown(
    client, pending_user, mock_resend
):

    mock_resend.side_effect = ValueError(
        "Resend cooldown active."
    )

    response = client.post(
        "/auth/resend-otp",
        data={"csrf_token": get_csrf_token(client)},
        follow_redirects=True
    )

    assert response.status_code == 200

    assert (
        b"Unable to resend the code right now."
        in response.data
    )


def test_resend_without_session(client, mock_resend):

    response = client.post(
        "/auth/resend-otp",
        data={"csrf_token": get_csrf_token(client)}
    )

    assert response.status_code == 302
    assert response.location == "/auth/register"

    mock_resend.assert_not_called()


def test_resend_without_csrf(
    client, pending_user, mock_resend
):

    response = client.post("/auth/resend-otp")

    assert response.status_code == 400

    mock_resend.assert_not_called()


def test_resend_get_not_allowed(client, mock_resend):

    response = client.get("/auth/resend-otp")

    assert response.status_code == 405

    mock_resend.assert_not_called()


def test_resend_expired_session(
    client, pending_user, mock_resend
):

    with client.session_transaction() as session:

        session["pending_started_at"] -= 1801

    response = client.post(
        "/auth/resend-otp",
        data={"csrf_token": get_csrf_token(client)}
    )

    assert response.status_code == 302
    assert response.location == "/auth/register"

    mock_resend.assert_not_called()


def test_resend_rate_limit(
    client, pending_user, mock_resend
):

    data = {
        "csrf_token": get_csrf_token(client)
    }

    for _ in range(3):

        response = client.post(
            "/auth/resend-otp",
            data=data
        )

        assert response.status_code == 302

    response = client.post(
        "/auth/resend-otp",
        data=data
    )

    assert response.status_code == 429
    assert mock_resend.call_count == 3


def test_resend_does_not_extend_session(
    client, pending_user, mock_resend
):

    with client.session_transaction() as session:

        original_timestamp = session["pending_started_at"]

    client.post(
        "/auth/resend-otp",
        data={"csrf_token": get_csrf_token(client)}
    )

    with client.session_transaction() as session:

        assert (
            session["pending_started_at"]
            == original_timestamp
        )



@pytest.fixture(autouse=True)
def mock_countdown(monkeypatch):

    monkeypatch.setattr(
        "app.routes.auth.get_resend_remaining_seconds",
        lambda user_id: 60
    )
