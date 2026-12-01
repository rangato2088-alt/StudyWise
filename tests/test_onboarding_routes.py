
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock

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
        display_name="Test Student",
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


@pytest.fixture
def services(monkeypatch):

    save = Mock()

    monkeypatch.setattr(
        "app.routes.onboarding.save_student_preferences",
        save
    )

    monkeypatch.setattr(
        "app.routes.onboarding.get_student_preferences",
        lambda user_id: None
    )

    monkeypatch.setattr(
        "app.routes.onboarding.has_personalization_consent",
        lambda user_id: False
    )

    return save


def valid_preferences():

    return {
        "timezone_name": "Asia/Colombo",
        "study_style": "25_5",
        "consent_granted": "no"
    }


def test_unauthenticated_onboarding(client):

    response = client.get("/onboarding/")

    assert response.status_code == 302
    assert response.location.endswith("/auth/login")


def test_unauthenticated_submission(client, services):

    response = client.post(
        "/onboarding/",
        data=valid_preferences()
    )

    assert response.status_code == 302
    services.assert_not_called()


def test_onboarding_page(authenticated_client, services):

    response = authenticated_client.get("/onboarding/")

    assert response.status_code == 200
    assert b"Make StudyWise yours." in response.data


def test_save_preferences(authenticated_client, services):

    response = authenticated_client.post(
        "/onboarding/",
        data=valid_preferences()
    )

    assert response.status_code == 302
    assert response.location.endswith("/academic-dashboard/")

    services.assert_called_once_with(
        user_id=123,
        timezone_name="Asia/Colombo",
        study_style="25_5",
        temporary_trial=False,
        consent_granted=False
    )


def test_personalization_allowed(
    authenticated_client,
    services
):

    data = valid_preferences()
    data["consent_granted"] = "yes"

    response = authenticated_client.post(
        "/onboarding/",
        data=data
    )

    assert response.status_code == 302

    assert services.call_args.kwargs[
        "consent_granted"
    ] is True


def test_missing_consent(authenticated_client, services):

    data = valid_preferences()
    data.pop("consent_granted")

    response = authenticated_client.post(
        "/onboarding/",
        data=data
    )

    assert response.status_code == 400
    services.assert_not_called()


def test_temporary_trial(authenticated_client, services):

    data = valid_preferences()
    data["study_style"] = "UNSURE"
    data["temporary_trial"] = "yes"

    response = authenticated_client.post(
        "/onboarding/",
        data=data
    )

    assert response.status_code == 302

    assert services.call_args.kwargs[
        "temporary_trial"
    ] is True


def test_invalid_preferences(
    authenticated_client,
    services
):

    services.side_effect = ValueError(
        "Invalid timezone."
    )

    response = authenticated_client.post(
        "/onboarding/",
        data=valid_preferences()
    )

    assert response.status_code == 400


def test_student_cannot_change_another_account(
    authenticated_client,
    services
):

    data = valid_preferences()
    data["user_id"] = "999"

    response = authenticated_client.post(
        "/onboarding/",
        data=data
    )

    assert response.status_code == 302
    assert services.call_args.kwargs["user_id"] == 123


def test_onboarding_csrf_protection(
    app,
    authenticated_client,
    services
):

    app.config["WTF_CSRF_ENABLED"] = True

    response = authenticated_client.post(
        "/onboarding/",
        data=valid_preferences()
    )

    assert response.status_code == 400
    services.assert_not_called()


@pytest.mark.parametrize(
    "completed, expected_status",
    [(False, 302), (True, 302)]
)
def test_automatic_onboarding(
    authenticated_client,
    monkeypatch,
    completed,
    expected_status
):

    monkeypatch.setattr(
        "app.routes.auth.is_onboarding_complete",
        lambda user_id: completed
    )

    response = authenticated_client.get(
        "/auth/workspace"
    )

    assert response.status_code == expected_status

    if not completed:
        assert response.location.endswith("/onboarding/")
    else:
        assert response.location.endswith("/academic-dashboard/")


@pytest.mark.parametrize("completed", [False, True])
def test_dashboard_preserves_onboarding_gate(authenticated_client, monkeypatch, completed):
    monkeypatch.setattr("app.routes.planning.is_onboarding_complete", lambda user_id: completed)
    dashboard = Mock(return_value={
        "main_task_count": 0, "pending_task_count": 0, "completed_task_count": 0,
        "remaining_focus_minutes": 0, "ready_task_count": 0, "blocked_task_count": 0,
        "upcoming": [], "deadlines": [], "calendars": [], "timezone_name": "Asia/Colombo",
    })
    monkeypatch.setattr("app.routes.dashboard.get_academic_dashboard", dashboard)
    response = authenticated_client.get("/academic-dashboard/")
    if completed:
        assert response.status_code == 200
        assert b"Academic dashboard" in response.data
        assert b"Sign out" in response.data
        dashboard.assert_called_once_with(123)
    else:
        assert response.status_code == 302
        assert response.location.endswith("/onboarding/")
        dashboard.assert_not_called()
