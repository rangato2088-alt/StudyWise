
from datetime import date, datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app import create_app
from app.extensions import db, limiter


@pytest.fixture
def app():

    application = create_app()

    application.config.update(
        TESTING=True,
        WTF_CSRF_ENABLED=False
    )

    with application.app_context():

        limiter.reset()

        yield application

        limiter.reset()


@pytest.fixture
def client(app):

    return app.test_client()


@pytest.fixture
def authenticated_client(client, monkeypatch):

    user = SimpleNamespace(
        user_id=123,
        session_version=1,
        display_name="Planning Test Student",
        account_status="ACTIVE",
        email_verified_at_utc=datetime.now(timezone.utc)
    )

    monkeypatch.setattr(
        db.session,
        "get",
        lambda *args, **kwargs: user
    )

    monkeypatch.setattr(
        "app.routes.planning.is_onboarding_complete",
        lambda user_id: True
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
def period():

    return SimpleNamespace(
        period_id=1,
        user_id=123,
        start_date=date(2026, 12, 1),
        end_date=date(2026, 12, 7),
        length_kind="7_DAYS",
        allocation_percent=80,
        period_status="DRAFT",
        input_revision=1
    )


@pytest.fixture
def services(monkeypatch, period):

    mocks = SimpleNamespace(

        create=Mock(return_value=period),

        update=Mock(return_value=period),

        get=Mock(return_value=period),

        list=Mock(return_value=[period]),

        active=Mock(return_value=None)
    )

    monkeypatch.setattr(
        "app.routes.planning.create_planning_period",
        mocks.create
    )

    monkeypatch.setattr(
        "app.routes.planning.update_planning_period",
        mocks.update
    )

    monkeypatch.setattr(
        "app.routes.planning.get_planning_period",
        mocks.get
    )

    monkeypatch.setattr(
        "app.routes.planning.get_planning_periods",
        mocks.list
    )

    monkeypatch.setattr(
        "app.routes.planning.get_active_planning_period",
        mocks.active
    )

    return mocks


def valid_form():

    return {
        "start_date": "2026-12-01",
        "length_kind": "7_DAYS",
        "allocation_percent": "80"
    }


# ========================================
# AUTHENTICATION SECURITY
# ========================================

@pytest.mark.parametrize(
    "path",
    [
        "/planning/",
        "/planning/create",
        "/planning/1",
        "/planning/1/edit"
    ]
)
def test_anonymous_access_blocked(client, path):

    response = client.get(path)

    assert response.status_code == 302

    assert response.location.endswith(
        "/auth/login"
    )


def test_anonymous_creation_blocked(client, services):

    response = client.post(
        "/planning/create",
        data=valid_form()
    )

    assert response.status_code == 302

    services.create.assert_not_called()


def test_anonymous_edit_blocked(client, services):

    response = client.post(
        "/planning/1/edit",
        data=valid_form()
    )

    assert response.status_code == 302

    services.update.assert_not_called()


def test_incomplete_onboarding(
    authenticated_client,
    monkeypatch,
    services
):

    monkeypatch.setattr(
        "app.routes.planning.is_onboarding_complete",
        lambda user_id: False
    )

    response = authenticated_client.get(
        "/planning/"
    )

    assert response.status_code == 302

    assert response.location.endswith(
        "/onboarding/"
    )

    services.list.assert_not_called()


# ========================================
# PLANNING INTERFACE
# ========================================

def test_planning_index(
    authenticated_client,
    services
):

    response = authenticated_client.get(
        "/planning/"
    )

    assert response.status_code == 200

    assert b"Your planning periods" in response.data

    services.list.assert_called_once_with(123)


def test_empty_planning_index(
    authenticated_client,
    services
):

    services.list.return_value = []

    response = authenticated_client.get(
        "/planning/"
    )

    assert response.status_code == 200

    assert b"Create Your First Plan" in response.data


def test_create_page(
    authenticated_client,
    services
):

    response = authenticated_client.get(
        "/planning/create"
    )

    assert response.status_code == 200

    assert b"Create Planning Period" in response.data


def test_period_detail(
    authenticated_client,
    services
):

    response = authenticated_client.get(
        "/planning/1"
    )

    assert response.status_code == 200

    services.get.assert_called_once_with(123, 1)


def test_edit_page(
    authenticated_client,
    services
):

    response = authenticated_client.get(
        "/planning/1/edit"
    )

    assert response.status_code == 200

    assert b"Edit Planning Period" in response.data


# ========================================
# CREATE PLANNING PERIOD
# ========================================

def test_create_period(
    authenticated_client,
    services
):

    response = authenticated_client.post(
        "/planning/create",
        data=valid_form()
    )

    assert response.status_code == 302

    assert response.location.endswith(
        "/planning/1"
    )

    services.create.assert_called_once_with(
        user_id=123,
        start_date=date(2026, 12, 1),
        length_kind="7_DAYS",
        allocation_percent=80,
        custom_end_date=None
    )


def test_create_custom_period(
    authenticated_client,
    services
):

    data = valid_form()

    data["length_kind"] = "CUSTOM"
    data["end_date"] = "2026-12-20"

    response = authenticated_client.post(
        "/planning/create",
        data=data
    )

    assert response.status_code == 302

    assert services.create.call_args.kwargs[
        "custom_end_date"
    ] == date(2026, 12, 20)


def test_invalid_start_date(
    authenticated_client,
    services
):

    data = valid_form()

    data["start_date"] = "invalid-date"

    response = authenticated_client.post(
        "/planning/create",
        data=data
    )

    assert response.status_code == 400

    services.create.assert_not_called()


def test_invalid_allocation_format(
    authenticated_client,
    services
):

    data = valid_form()

    data["allocation_percent"] = "invalid"

    response = authenticated_client.post(
        "/planning/create",
        data=data
    )

    assert response.status_code == 400

    services.create.assert_not_called()


def test_create_service_validation(
    authenticated_client,
    services
):

    services.create.side_effect = ValueError(
        "Invalid allocation."
    )

    data = valid_form()

    data["allocation_percent"] = "75"

    response = authenticated_client.post(
        "/planning/create",
        data=data
    )

    assert response.status_code == 400


def test_cannot_create_for_another_student(
    authenticated_client,
    services
):

    data = valid_form()

    data["user_id"] = "999"

    response = authenticated_client.post(
        "/planning/create",
        data=data
    )

    assert response.status_code == 302

    assert services.create.call_args.kwargs[
        "user_id"
    ] == 123


# ========================================
# OWNERSHIP PROTECTION
# ========================================

def test_another_students_period_hidden(
    authenticated_client,
    services
):

    services.get.return_value = None

    response = authenticated_client.get(
        "/planning/999"
    )

    assert response.status_code == 404

    services.get.assert_called_once_with(
        123, 999
    )


def test_another_students_edit_page_blocked(
    authenticated_client,
    services
):

    services.get.return_value = None

    response = authenticated_client.get(
        "/planning/999/edit"
    )

    assert response.status_code == 404


def test_another_students_update_blocked(
    authenticated_client,
    services
):

    services.get.return_value = None

    response = authenticated_client.post(
        "/planning/999/edit",
        data=valid_form()
    )

    assert response.status_code == 404

    services.update.assert_not_called()


# ========================================
# EDIT PLANNING PERIOD
# ========================================

def test_update_draft(
    authenticated_client,
    services
):

    response = authenticated_client.post(
        "/planning/1/edit",
        data=valid_form()
    )

    assert response.status_code == 302

    services.update.assert_called_once_with(
        user_id=123,
        period_id=1,
        start_date=date(2026, 12, 1),
        length_kind="7_DAYS",
        allocation_percent=80,
        custom_end_date=None
    )


@pytest.mark.parametrize(
    "status",
    ["ACTIVE", "CLOSED"]
)
def test_non_draft_update_blocked(
    authenticated_client,
    services,
    period,
    status
):

    period.period_status = status

    response = authenticated_client.post(
        "/planning/1/edit",
        data=valid_form()
    )

    assert response.status_code == 302

    services.update.assert_not_called()


def test_update_validation_error(
    authenticated_client,
    services
):

    services.update.side_effect = ValueError(
        "Invalid planning period."
    )

    response = authenticated_client.post(
        "/planning/1/edit",
        data=valid_form()
    )

    assert response.status_code == 400


# ========================================
# CSRF SECURITY
# ========================================

def test_create_csrf_protection(
    app,
    authenticated_client,
    services
):

    app.config["WTF_CSRF_ENABLED"] = True

    response = authenticated_client.post(
        "/planning/create",
        data=valid_form()
    )

    assert response.status_code == 400

    services.create.assert_not_called()


def test_edit_csrf_protection(
    app,
    authenticated_client,
    services
):

    app.config["WTF_CSRF_ENABLED"] = True

    response = authenticated_client.post(
        "/planning/1/edit",
        data=valid_form()
    )

    assert response.status_code == 400

    services.update.assert_not_called()


# Direct sidebar shortcuts use only the signed-in student's planning periods.
@pytest.mark.parametrize("path,target", [
    ("/availability/", "/availability/1"),
    ("/schedules/", "/schedules/1/"),
    ("/what-if/", "/what-if/period/1"),
])
def test_workspace_tool_direct_navigation(authenticated_client, services, path, target):
    response = authenticated_client.get(path)
    assert response.status_code == 302
    assert response.headers["Location"] == target
    services.list.assert_called_once_with(123)


@pytest.mark.parametrize("path,title", [
    ("/availability/", b"Availability"),
    ("/schedules/", b"Open calendar"),
    ("/what-if/", b"What-if simulator"),
])
def test_workspace_tool_without_period(authenticated_client, services, path, title):
    services.list.return_value = []
    response = authenticated_client.get(path)
    assert response.status_code == 200
    assert title in response.data
    assert b"No open planning period" in response.data


def test_workspace_tool_ambiguous_drafts(authenticated_client, services, period):
    other = SimpleNamespace(**vars(period))
    other.period_id = 2
    services.list.return_value = [period, other]
    response = authenticated_client.get("/what-if/")
    assert response.status_code == 200
    assert b"Select a planning period" in response.data
    assert b'/what-if/period/1' in response.data and b'/what-if/period/2' in response.data


def test_workspace_tool_prefers_active(authenticated_client, services, period):
    other = SimpleNamespace(**vars(period))
    other.period_id = 2
    other.period_status = "ACTIVE"
    services.list.return_value = [period, other]
    response = authenticated_client.get("/what-if/")
    assert response.status_code == 302
    assert response.headers["Location"] == "/what-if/period/2"
