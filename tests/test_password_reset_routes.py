
from datetime import datetime, timezone
from unittest.mock import Mock

import pytest

from app import create_app
from app.extensions import limiter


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
def services(monkeypatch):

    request_reset = Mock(return_value=None)
    verify = Mock(return_value=True)
    reset = Mock(return_value=True)

    monkeypatch.setattr(
        "app.routes.auth.request_password_reset",
        request_reset
    )

    monkeypatch.setattr(
        "app.routes.auth.verify_password_reset_otp",
        verify
    )

    monkeypatch.setattr(
        "app.routes.auth.reset_password",
        reset
    )

    return request_reset, verify, reset


def prepare_recovery(client, verified=False):

    with client.session_transaction() as session:

        session["reset_email"] = "student@example.com"

        session["reset_started_at"] = int(
            datetime.now(timezone.utc).timestamp()
        )

        if verified:
            session["reset_otp_verified"] = True


def password_data():

    return {
        "otp": "123456",
        "password": "StudyWise@New2026!",
        "confirm_password": "StudyWise@New2026!"
    }


def test_forgot_password_page(client):

    response = client.get("/auth/forgot-password")

    assert response.status_code == 200


def test_invalid_recovery_email(client, services):

    response = client.post(
        "/auth/forgot-password",
        data={"email": "invalid-email"}
    )

    assert response.status_code == 400

    services[0].assert_not_called()


def test_valid_recovery_request(client, services):

    response = client.post(
        "/auth/forgot-password",
        data={"email": "student@example.com"}
    )

    assert response.status_code == 302

    assert response.location.endswith(
        "/auth/verify-reset-otp"
    )

    services[0].assert_called_once_with(
        "student@example.com"
    )


def test_generic_recovery_response(client, services):

    response = client.post(
        "/auth/forgot-password",
        data={"email": "unknown@example.com"},
        follow_redirects=True
    )

    assert response.status_code == 200

    assert b"If your account is eligible" in response.data


def test_verification_without_session(client):

    response = client.get("/auth/verify-reset-otp")

    assert response.status_code == 302

    assert response.location.endswith(
        "/auth/forgot-password"
    )


def test_expired_recovery_session(client):

    prepare_recovery(client)

    with client.session_transaction() as session:

        session["reset_started_at"] -= 901

    response = client.get("/auth/verify-reset-otp")

    assert response.status_code == 302

    assert response.location.endswith(
        "/auth/forgot-password"
    )


def test_invalid_recovery_otp(client, services):

    prepare_recovery(client)

    services[1].return_value = False

    response = client.post(
        "/auth/verify-reset-otp",
        data={"otp": "123456"}
    )

    assert response.status_code == 400

    with client.session_transaction() as session:

        assert "reset_otp_verified" not in session


def test_valid_recovery_otp(client, services):

    prepare_recovery(client)

    response = client.post(
        "/auth/verify-reset-otp",
        data={"otp": "123456"}
    )

    assert response.status_code == 302

    assert response.location.endswith(
        "/auth/reset-password"
    )

    with client.session_transaction() as session:

        assert session["reset_otp_verified"] is True
        assert "otp" not in session


def test_reset_without_verification(client):

    prepare_recovery(client)

    response = client.get("/auth/reset-password")

    assert response.status_code == 302

    assert response.location.endswith(
        "/auth/verify-reset-otp"
    )


def test_reset_password_mismatch(client, services):

    prepare_recovery(client, verified=True)

    data = password_data()
    data["confirm_password"] = "DifferentPassword123!"

    response = client.post(
        "/auth/reset-password",
        data=data
    )

    assert response.status_code == 400

    services[2].assert_not_called()


def test_reset_weak_password(client, services):

    prepare_recovery(client, verified=True)

    response = client.post(
        "/auth/reset-password",
        data={
            "otp": "123456",
            "password": "short",
            "confirm_password": "short"
        }
    )

    assert response.status_code == 400

    services[2].assert_not_called()


def test_reset_revalidates_otp(client, services):

    prepare_recovery(client, verified=True)

    services[2].return_value = False

    response = client.post(
        "/auth/reset-password",
        data=password_data()
    )

    assert response.status_code == 302

    assert response.location.endswith(
        "/auth/verify-reset-otp"
    )

    with client.session_transaction() as session:

        assert "reset_otp_verified" not in session


def test_successful_password_reset(client, services):

    prepare_recovery(client, verified=True)

    response = client.post(
        "/auth/reset-password",
        data=password_data()
    )

    assert response.status_code == 302

    assert response.location.endswith("/auth/login")

    services[2].assert_called_once_with(
        "student@example.com",
        "123456",
        "StudyWise@New2026!"
    )

    with client.session_transaction() as session:

        assert "reset_email" not in session
        assert "reset_otp_verified" not in session
        assert "user_id" not in session


def test_resend_invalidates_verification(client, services):

    prepare_recovery(client, verified=True)

    response = client.post("/auth/resend-reset-otp")

    assert response.status_code == 302

    services[0].assert_called_once_with(
        "student@example.com"
    )

    with client.session_transaction() as session:

        assert "reset_otp_verified" not in session


def test_recovery_rate_limit(client, services):

    for _ in range(3):

        response = client.post(
            "/auth/forgot-password",
            data={"email": "student@example.com"}
        )

        assert response.status_code == 302

    response = client.post(
        "/auth/forgot-password",
        data={"email": "student@example.com"}
    )

    assert response.status_code == 429


@pytest.mark.parametrize(
    "endpoint",
    [
        "/auth/forgot-password",
        "/auth/verify-reset-otp",
        "/auth/resend-reset-otp",
        "/auth/reset-password"
    ]
)
def test_recovery_csrf_protection(app, client, endpoint):

    app.config["WTF_CSRF_ENABLED"] = True

    response = client.post(endpoint)

    assert response.status_code == 400
    assert b"CSRF" in response.data
