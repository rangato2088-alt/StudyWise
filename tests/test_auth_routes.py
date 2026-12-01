
import re
import pytest

from unittest.mock import Mock
from app import create_app


@pytest.fixture
def client():

    app = create_app()
    app.config["TESTING"] = True

    with app.test_client() as client:
        yield client


@pytest.fixture
def mock_registration(monkeypatch):

    mock_service = Mock(return_value=123)

    monkeypatch.setattr(
        "app.routes.auth.register_account",
        mock_service
    )

    return mock_service


def get_csrf_token(client):

    response = client.get("/auth/register")

    html = response.get_data(as_text=True)

    match = re.search(
        r'name="csrf_token"\s+value="([^"]+)"',
        html
    )

    assert match is not None

    return match.group(1)


def valid_form(client):

    return {
        "csrf_token": get_csrf_token(client),
        "display_name": "Test Student",
        "email": "student@example.com",
        "password": "TestPassword123!",
        "confirm_password": "TestPassword123!"
    }


def test_registration_page(client):

    response = client.get("/auth/register")

    assert response.status_code == 200
    assert b"Create your account" in response.data


def test_registration_missing_fields(
    client, mock_registration
):

    data = valid_form(client)
    data["display_name"] = ""

    response = client.post("/auth/register", data=data)

    assert response.status_code == 400
    mock_registration.assert_not_called()


def test_registration_weak_password(
    client, mock_registration
):

    data = valid_form(client)
    data["password"] = "123"
    data["confirm_password"] = "123"

    response = client.post("/auth/register", data=data)

    assert response.status_code == 400
    mock_registration.assert_not_called()


def test_registration_password_mismatch(
    client, mock_registration
):

    data = valid_form(client)
    data["confirm_password"] = "DifferentPassword123!"

    response = client.post("/auth/register", data=data)

    assert response.status_code == 400
    mock_registration.assert_not_called()


def test_registration_missing_csrf(
    client, mock_registration
):

    response = client.post("/auth/register")

    assert response.status_code == 400
    mock_registration.assert_not_called()


def test_registration_valid_input(
    client, mock_registration
):

    response = client.post(
        "/auth/register",
        data=valid_form(client)
    )

    assert response.status_code == 302
    assert response.location == "/auth/verify-email"

    mock_registration.assert_called_once_with(
        "Test Student",
        "student@example.com",
        "TestPassword123!"
    )


def test_registration_pending_session(
    client, mock_registration
):

    client.post(
        "/auth/register",
        data=valid_form(client)
    )

    with client.session_transaction() as session:

        assert session["pending_user_id"] == 123

        assert isinstance(
            session["pending_started_at"],
            int
        )

        assert "user_id" not in session


def test_registration_duplicate_account(
    client, mock_registration
):

    mock_registration.side_effect = ValueError(
        "Account already exists."
    )

    response = client.post(
        "/auth/register",
        data=valid_form(client)
    )

    assert response.status_code == 400
    assert b"Unable to create account." in response.data

    with client.session_transaction() as session:

        assert "pending_user_id" not in session


def test_registration_rate_limit(
    client, mock_registration
):

    for _ in range(5):

        response = client.post(
            "/auth/register",
            data=valid_form(client)
        )

        assert response.status_code == 302

    response = client.post(
        "/auth/register",
        data=valid_form(client)
    )

    assert response.status_code == 429
    assert mock_registration.call_count == 5
