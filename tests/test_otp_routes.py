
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
def mock_verification(monkeypatch):

    service = Mock(return_value=True)

    monkeypatch.setattr(
        "app.routes.auth.verify_email_otp",
        service
    )

    return service


def get_csrf_token(client, path="/auth/verify-email"):

    response = client.get(path)

    html = response.get_data(as_text=True)

    match = re.search(
        r'name="csrf_token"\s+value="([^"]+)"',
        html
    )

    assert match is not None

    return match.group(1)


def test_correct_otp(
    client, pending_user, mock_verification
):

    response = client.post(
        "/auth/verify-email",
        data={
            "csrf_token": get_csrf_token(client),
            "otp": "123456"
        }
    )

    assert response.status_code == 302

    assert (
        response.location
        == "/auth/verification-complete"
    )

    mock_verification.assert_called_once_with(
        123, "123456"
    )


def test_incorrect_otp(
    client, pending_user, mock_verification
):

    mock_verification.return_value = False

    response = client.post(
        "/auth/verify-email",
        data={
            "csrf_token": get_csrf_token(client),
            "otp": "654321"
        }
    )

    assert response.status_code == 400

    assert (
        b"Invalid or expired verification code."
        in response.data
    )

    with client.session_transaction() as session:

        assert session["pending_user_id"] == 123


def test_invalid_otp_format(
    client, pending_user, mock_verification
):

    response = client.post(
        "/auth/verify-email",
        data={
            "csrf_token": get_csrf_token(client),
            "otp": "ABC123"
        }
    )

    assert response.status_code == 400
    mock_verification.assert_not_called()


def test_otp_without_csrf(
    client, pending_user, mock_verification
):

    response = client.post(
        "/auth/verify-email",
        data={"otp": "123456"}
    )

    assert response.status_code == 400
    mock_verification.assert_not_called()


def test_otp_without_pending_session(
    client, mock_verification
):

    token = get_csrf_token(
        client, "/auth/register"
    )

    response = client.post(
        "/auth/verify-email",
        data={
            "csrf_token": token,
            "otp": "123456"
        }
    )

    assert response.status_code == 302
    assert response.location == "/auth/register"

    mock_verification.assert_not_called()


def test_successful_otp_clears_session(
    client, pending_user, mock_verification
):

    client.post(
        "/auth/verify-email",
        data={
            "csrf_token": get_csrf_token(client),
            "otp": "123456"
        }
    )

    with client.session_transaction() as session:

        assert "pending_user_id" not in session
        assert "pending_started_at" not in session
        assert "user_id" not in session


def test_otp_rate_limit(
    client, pending_user, mock_verification
):

    mock_verification.return_value = False

    data = {
        "csrf_token": get_csrf_token(client),
        "otp": "123456"
    }

    for _ in range(10):

        response = client.post(
            "/auth/verify-email",
            data=data
        )

        assert response.status_code == 400

    response = client.post(
        "/auth/verify-email",
        data=data
    )

    assert response.status_code == 429

    assert mock_verification.call_count == 10



@pytest.fixture(autouse=True)
def mock_countdown(monkeypatch):

    monkeypatch.setattr(
        "app.routes.auth.get_resend_remaining_seconds",
        lambda user_id: 30
    )
