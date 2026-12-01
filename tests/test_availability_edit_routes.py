
from datetime import date, time
from types import SimpleNamespace
from unittest.mock import Mock
import re

import pytest

from app import create_app

import app.routes.availability as availability_routes


EDIT_URL = "/availability/1/rules/5/edit"


# ========================================
# TEST APPLICATION
# ========================================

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


# ========================================
# AUTHENTICATED STUDENT
# ========================================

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


# ========================================
# MOCK AVAILABILITY SERVICES
# ========================================

@pytest.fixture
def services(monkeypatch):

    period = SimpleNamespace(
        period_id=1,
        user_id=123,
        start_date=date(2026, 12, 7),
        end_date=date(2026, 12, 20),
        period_status="DRAFT",
        allocation_percent=80
    )

    rule = SimpleNamespace(
        availability_rule_id=5,
        period_id=1,
        rule_kind="WEEKLY",
        iso_weekday=1,
        specific_local_date=None,
        start_local_time=time(8, 0),
        end_local_time=time(12, 0),
        valid_from_date=None,
        valid_to_date=None,
        is_enabled=True
    )

    get_period = Mock(return_value=period)

    get_rule = Mock(return_value=rule)

    update_rule = Mock(return_value=rule)

    monkeypatch.setattr(
        availability_routes,
        "get_planning_period",
        get_period
    )

    monkeypatch.setattr(
        availability_routes,
        "get_availability_rule",
        get_rule
    )

    monkeypatch.setattr(
        availability_routes,
        "update_availability_rule",
        update_rule
    )

    monkeypatch.setattr(
        availability_routes,
        "get_student_today",
        lambda user_id: date(2026, 11, 25)
    )

    return SimpleNamespace(
        period=period,
        rule=rule,
        get_period=get_period,
        get_rule=get_rule,
        update=update_rule
    )


# ========================================
# FORM HELPERS
# ========================================

def weekly_form():

    return {
        "rule_kind": "WEEKLY",
        "iso_weekday": "1",
        "start_local_time": "09:00",
        "end_local_time": "12:00"
    }


def get_csrf_token(client):

    response = client.get(EDIT_URL)

    assert response.status_code == 200

    match = re.search(
        r'name="csrf_token"\s+value="([^"]+)"',
        response.get_data(as_text=True)
    )

    assert match is not None

    return match.group(1)


def submit_edit(client, data):

    form_data = data.copy()

    form_data["csrf_token"] = get_csrf_token(client)

    return client.post(
        EDIT_URL,
        data=form_data
    )


# ========================================
# EDIT PAGE TESTS
# ========================================

def test_edit_page_loads(
    authenticated_client,
    services
):

    response = authenticated_client.get(EDIT_URL)

    assert response.status_code == 200

    assert b"Edit study availability" in response.data


def test_existing_times_displayed(
    authenticated_client,
    services
):

    response = authenticated_client.get(EDIT_URL)

    assert b'value="08:00"' in response.data

    assert b'value="12:00"' in response.data


def test_edit_page_contains_csrf_token(
    authenticated_client,
    services
):

    assert get_csrf_token(authenticated_client)


def test_edit_page_checks_ownership(
    authenticated_client,
    services
):

    authenticated_client.get(EDIT_URL)

    services.get_period.assert_called_once_with(
        123,
        1
    )

    services.get_rule.assert_called_once_with(
        123,
        1,
        5
    )


def test_specific_date_values_displayed(
    authenticated_client,
    services
):

    services.rule.rule_kind = "ONE_DATE"

    services.rule.iso_weekday = None

    services.rule.specific_local_date = date(
        2026, 12, 10
    )

    response = authenticated_client.get(EDIT_URL)

    assert response.status_code == 200

    assert b'value="2026-12-10"' in response.data


def test_disabled_rule_edit_page(
    authenticated_client,
    services
):

    services.rule.is_enabled = False

    response = authenticated_client.get(EDIT_URL)

    assert response.status_code == 200

    assert b"Disabled" in response.data


# ========================================
# SUCCESSFUL EDIT TESTS
# ========================================

def test_update_weekly_rule(
    authenticated_client,
    services
):

    response = submit_edit(
        authenticated_client,
        weekly_form()
    )

    assert response.status_code == 302

    services.update.assert_called_once_with(
        user_id=123,
        period_id=1,
        rule_id=5,
        rule_kind="WEEKLY",
        iso_weekday=1,
        specific_local_date=None,
        start_local_time=time(9, 0),
        end_local_time=time(12, 0),
        valid_from_date=None,
        valid_to_date=None
    )


def test_convert_to_specific_date(
    authenticated_client,
    services
):

    response = submit_edit(
        authenticated_client,
        {
            "rule_kind": "ONE_DATE",
            "specific_local_date": "2026-12-10",
            "start_local_time": "09:00",
            "end_local_time": "12:00"
        }
    )

    assert response.status_code == 302

    arguments = services.update.call_args.kwargs

    assert arguments["rule_kind"] == "ONE_DATE"

    assert arguments["iso_weekday"] is None

    assert arguments["specific_local_date"] == (
        date(2026, 12, 10)
    )


def test_update_weekly_date_range(
    authenticated_client,
    services
):

    data = weekly_form()

    data["valid_from_date"] = "2026-12-07"

    data["valid_to_date"] = "2026-12-14"

    response = submit_edit(
        authenticated_client,
        data
    )

    assert response.status_code == 302

    arguments = services.update.call_args.kwargs

    assert arguments["valid_from_date"] == (
        date(2026, 12, 7)
    )

    assert arguments["valid_to_date"] == (
        date(2026, 12, 14)
    )


def test_successful_edit_redirects(
    authenticated_client,
    services
):

    response = submit_edit(
        authenticated_client,
        weekly_form()
    )

    assert response.headers["Location"].endswith(
        "/availability/1"
    )


# ========================================
# INVALID INPUT TESTS
# ========================================

@pytest.mark.parametrize(
    "field, value",
    [
        ("rule_kind", "INVALID"),
        ("start_local_time", "invalid"),
        ("end_local_time", "invalid"),
        ("iso_weekday", "invalid"),
        ("valid_from_date", "invalid"),
        ("valid_to_date", "invalid")
    ]
)
def test_invalid_edit_input(
    authenticated_client,
    services,
    field,
    value
):

    data = weekly_form()

    data[field] = value

    response = submit_edit(
        authenticated_client,
        data
    )

    assert response.status_code == 400

    services.update.assert_not_called()


def test_past_specific_date_rejected(
    authenticated_client,
    services
):

    response = submit_edit(
        authenticated_client,
        {
            "rule_kind": "ONE_DATE",
            "specific_local_date": "2026-11-24",
            "start_local_time": "09:00",
            "end_local_time": "12:00"
        }
    )

    assert response.status_code == 400

    services.update.assert_not_called()


def test_service_validation_failure(
    authenticated_client,
    services
):

    services.update.side_effect = ValueError(
        "Invalid availability time."
    )

    response = submit_edit(
        authenticated_client,
        weekly_form()
    )

    assert response.status_code == 400

    assert b"Edit study availability" in response.data


def test_failed_edit_preserves_submitted_values(
    authenticated_client,
    services
):

    services.update.side_effect = ValueError(
        "Invalid availability time."
    )

    data = weekly_form()

    data["start_local_time"] = "14:00"

    response = submit_edit(
        authenticated_client,
        data
    )

    assert response.status_code == 400

    assert b'value="14:00"' in response.data


# ========================================
# OWNERSHIP PROTECTION
# ========================================

def test_unowned_period_rejected(
    authenticated_client,
    services
):

    services.get_period.return_value = None

    response = authenticated_client.get(EDIT_URL)

    assert response.status_code == 404

    services.get_rule.assert_not_called()

    services.update.assert_not_called()


def test_unowned_rule_rejected(
    authenticated_client,
    services
):

    services.get_rule.return_value = None

    response = authenticated_client.get(EDIT_URL)

    assert response.status_code == 404

    services.update.assert_not_called()


def test_unowned_rule_post_rejected(
    authenticated_client,
    services
):

    token = get_csrf_token(authenticated_client)

    services.get_rule.return_value = None

    data = weekly_form()

    data["csrf_token"] = token

    response = authenticated_client.post(
        EDIT_URL,
        data=data
    )

    assert response.status_code == 404

    services.update.assert_not_called()


# ========================================
# READ-ONLY PERIOD PROTECTION
# ========================================

@pytest.mark.parametrize(
    "status",
    ["ACTIVE", "CLOSED"]
)
def test_read_only_period_get(
    authenticated_client,
    services,
    status
):

    services.period.period_status = status

    response = authenticated_client.get(EDIT_URL)

    assert response.status_code == 302

    services.update.assert_not_called()


@pytest.mark.parametrize(
    "status",
    ["ACTIVE", "CLOSED"]
)
def test_read_only_period_post(
    authenticated_client,
    services,
    status
):

    token = get_csrf_token(authenticated_client)

    services.period.period_status = status

    data = weekly_form()

    data["csrf_token"] = token

    response = authenticated_client.post(
        EDIT_URL,
        data=data
    )

    assert response.status_code == 302

    services.update.assert_not_called()


# ========================================
# AUTHENTICATION PROTECTION
# ========================================

def test_login_required(client):

    response = client.get(EDIT_URL)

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

    response = authenticated_client.get(EDIT_URL)

    assert response.status_code == 302

    assert "onboarding" in response.headers["Location"]

    services.update.assert_not_called()


# ========================================
# CSRF SECURITY TESTS
# ========================================

def test_missing_csrf_token_rejected(
    authenticated_client,
    services
):

    response = authenticated_client.post(
        EDIT_URL,
        data=weekly_form()
    )

    assert response.status_code == 400

    services.update.assert_not_called()


def test_invalid_csrf_token_rejected(
    authenticated_client,
    services
):

    get_csrf_token(authenticated_client)

    data = weekly_form()

    data["csrf_token"] = "invalid-token"

    response = authenticated_client.post(
        EDIT_URL,
        data=data
    )

    assert response.status_code == 400

    services.update.assert_not_called()


def test_token_from_another_session_rejected(
    app,
    authenticated_client,
    services
):

    token = get_csrf_token(authenticated_client)

    another_client = app.test_client()

    get_csrf_token(another_client)

    data = weekly_form()

    data["csrf_token"] = token

    response = another_client.post(
        EDIT_URL,
        data=data
    )

    assert response.status_code == 400

    services.update.assert_not_called()


# ========================================
# HTTP METHOD PROTECTION
# ========================================

def test_delete_method_not_allowed(
    authenticated_client,
    services
):

    token = get_csrf_token(authenticated_client)

    response = authenticated_client.delete(
        EDIT_URL,
        headers={"X-CSRFToken": token}
    )

    assert response.status_code == 405

    services.update.assert_not_called()
