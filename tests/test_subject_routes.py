
from datetime import date
from types import SimpleNamespace
from unittest.mock import Mock
import re

import pytest

from app import create_app
import app.routes.subjects as routes


@pytest.fixture
def app():

    application = create_app()

    application.config.update(
        TESTING=True,
        WTF_CSRF_ENABLED=True,
        RATELIMIT_ENABLED=False
    )

    return application


@pytest.fixture
def client(app):

    return app.test_client()


@pytest.fixture
def authenticated_client(app, monkeypatch):

    student = SimpleNamespace(
        user_id=123,
        display_name="Test Student",
        account_status="ACTIVE",
        email_verified_at_utc=date(2026, 11, 25),
        session_version=1
    )

    monkeypatch.setattr(
        "app.services.session_service.get_authenticated_user",
        lambda: student
    )

    monkeypatch.setattr(
        "app.routes.planning.is_onboarding_complete",
        lambda user_id: True
    )

    return app.test_client()


@pytest.fixture
def services(monkeypatch):

    subject = SimpleNamespace(
        subject_id=5,
        user_id=123,
        subject_name="Data Structures"
    )

    mocks = SimpleNamespace(
        get_subjects=Mock(return_value=[subject]),
        get_subject=Mock(return_value=subject),
        create_subject=Mock(return_value=subject),
        update_subject=Mock(return_value=subject),
        delete_subject=Mock()
    )

    for name, mock in vars(mocks).items():

        monkeypatch.setattr(routes, name, mock)

    return mocks


def get_token(client):

    response = client.get("/subjects/")

    assert response.status_code == 200

    match = re.search(
        r'name="csrf_token"\s+value="([^"]+)"',
        response.get_data(as_text=True)
    )

    assert match is not None

    return match.group(1)


def submit(client, url, data=None):

    form_data = dict(data or {})

    form_data["csrf_token"] = get_token(client)

    return client.post(url, data=form_data)


def test_subject_page(authenticated_client, services):

    response = authenticated_client.get("/subjects/")

    assert response.status_code == 200
    assert b"My subjects" in response.data
    assert b"Data Structures" in response.data

    services.get_subjects.assert_called_once_with(123)


def test_create_subject(authenticated_client, services):

    response = submit(
        authenticated_client,
        "/subjects/create",
        {"subject_name": "Programming"}
    )

    assert response.status_code == 302

    services.create_subject.assert_called_once_with(
        user_id=123,
        subject_name="Programming"
    )


def test_duplicate_subject(authenticated_client, services):

    services.create_subject.side_effect = ValueError(
        "A subject with this name already exists."
    )

    response = submit(
        authenticated_client,
        "/subjects/create",
        {"subject_name": "Data Structures"}
    )

    assert response.status_code == 400


def test_edit_page(authenticated_client, services):

    response = authenticated_client.get(
        "/subjects/5/edit"
    )

    assert response.status_code == 200
    assert b'value="Data Structures"' in response.data


def test_update_subject(authenticated_client, services):

    response = submit(
        authenticated_client,
        "/subjects/5/edit",
        {"subject_name": "Algorithms"}
    )

    assert response.status_code == 302

    services.update_subject.assert_called_once_with(
        user_id=123,
        subject_id=5,
        subject_name="Algorithms"
    )


def test_invalid_update(authenticated_client, services):

    services.update_subject.side_effect = ValueError(
        "Invalid subject name."
    )

    response = submit(
        authenticated_client,
        "/subjects/5/edit",
        {"subject_name": ""}
    )

    assert response.status_code == 400


def test_delete_subject(authenticated_client, services):

    response = submit(
        authenticated_client,
        "/subjects/5/delete"
    )

    assert response.status_code == 302

    services.delete_subject.assert_called_once_with(
        user_id=123,
        subject_id=5
    )


def test_protected_subject_deletion(
    authenticated_client,
    services
):

    services.delete_subject.side_effect = ValueError(
        "Associated academic tasks exist."
    )

    response = submit(
        authenticated_client,
        "/subjects/5/delete"
    )

    assert response.status_code == 302

    with authenticated_client.session_transaction() as session:

        assert any(
            category == "error"
            for category, message
            in session.get("_flashes", [])
        )


def test_unauthorised_edit(authenticated_client, services):

    services.get_subject.return_value = None

    response = submit(
        authenticated_client,
        "/subjects/5/edit",
        {"subject_name": "Unauthorised"}
    )

    assert response.status_code == 404
    services.update_subject.assert_not_called()


def test_unauthorised_delete(
    authenticated_client,
    services
):

    services.get_subject.return_value = None

    response = submit(
        authenticated_client,
        "/subjects/5/delete"
    )

    assert response.status_code == 404
    services.delete_subject.assert_not_called()


def test_login_required(client):

    response = client.get("/subjects/")

    assert response.status_code == 302
    assert "login" in response.headers["Location"]


def test_onboarding_required(
    authenticated_client,
    services,
    monkeypatch
):

    monkeypatch.setattr(
        "app.routes.planning.is_onboarding_complete",
        lambda user_id: False
    )

    response = authenticated_client.get("/subjects/")

    assert response.status_code == 302
    assert "onboarding" in response.headers["Location"]

    services.get_subjects.assert_not_called()


@pytest.mark.parametrize(
    "url",
    [
        "/subjects/create",
        "/subjects/5/edit",
        "/subjects/5/delete"
    ]
)
def test_missing_csrf_token(
    authenticated_client,
    services,
    url
):

    response = authenticated_client.post(url)

    assert response.status_code == 400

    services.create_subject.assert_not_called()
    services.update_subject.assert_not_called()
    services.delete_subject.assert_not_called()


@pytest.mark.parametrize(
    "url",
    [
        "/subjects/create",
        "/subjects/5/delete"
    ]
)
def test_mutation_requires_post(
    authenticated_client,
    services,
    url
):

    response = authenticated_client.get(url)

    assert response.status_code == 405

    services.create_subject.assert_not_called()
    services.delete_subject.assert_not_called()
