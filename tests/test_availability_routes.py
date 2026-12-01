
from datetime import date, time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from flask import g

from app import create_app
from app.extensions import db

from app.services.capacity_service import (
    calculate_capacity
)

import app.routes.availability as availability_routes


# ========================================
# TEST APPLICATION
# ========================================

@pytest.fixture
def app():

    application = create_app()

    application.config.update(
        TESTING=True,
        WTF_CSRF_ENABLED=False,
        RATELIMIT_ENABLED=False
    )

    return application


@pytest.fixture
def client(app):

    return app.test_client()


# ========================================
# MOCK AUTHENTICATED STUDENT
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

    capacity = calculate_capacity(
        480,
        80
    )

    capacity["availability_configured"] = True

    get_period = Mock(return_value=period)

    get_rules = Mock(return_value=[])

    get_capacity = Mock(return_value=capacity)

    create_rule = Mock()

    update_status = Mock()

    delete_rule = Mock()

    monkeypatch.setattr(
        availability_routes,
        "get_planning_period",
        get_period
    )

    monkeypatch.setattr(
        availability_routes,
        "get_availability_rules",
        get_rules
    )

    monkeypatch.setattr(
        availability_routes,
        "get_planning_capacity",
        get_capacity
    )

    monkeypatch.setattr(
        availability_routes,
        "create_availability_rule",
        create_rule
    )

    monkeypatch.setattr(
        availability_routes,
        "set_availability_rule_enabled",
        update_status
    )

    monkeypatch.setattr(
        availability_routes,
        "delete_availability_rule",
        delete_rule
    )

    monkeypatch.setattr(
        availability_routes,
        "get_student_today",
        lambda user_id: date(2026, 11, 25)
    )

    return SimpleNamespace(
        period=period,
        get_period=get_period,
        get_rules=get_rules,
        get_capacity=get_capacity,
        create=create_rule,
        status=update_status,
        delete=delete_rule
    )


def weekly_form():

    return {
        "rule_kind": "WEEKLY",
        "iso_weekday": "1",
        "start_local_time": "08:00",
        "end_local_time": "12:00"
    }


# ========================================
# PAGE AND CAPACITY TESTS
# ========================================

def test_availability_page(
    authenticated_client,
    services
):

    response = authenticated_client.get(
        "/availability/1"
    )

    assert response.status_code == 200

    assert b"Study availability" in response.data


def test_capacity_display(
    authenticated_client,
    services
):

    response = authenticated_client.get(
        "/availability/1"
    )

    assert b"8h 00m" in response.data

    assert b"6h 24m" in response.data

    assert b"1h 36m" in response.data


def test_empty_rule_list(
    authenticated_client,
    services
):

    response = authenticated_client.get(
        "/availability/1"
    )

    assert b"No availability rules added yet" in response.data


def test_weekly_rule_display(
    authenticated_client,
    services
):

    services.get_rules.return_value = [
        SimpleNamespace(
            availability_rule_id=1,
            rule_kind="WEEKLY",
            iso_weekday=1,
            start_local_time=time(8, 0),
            end_local_time=time(12, 0),
            valid_from_date=None,
            valid_to_date=None,
            is_enabled=True
        )
    ]

    response = authenticated_client.get(
        "/availability/1"
    )

    assert b"Every Monday" in response.data


# ========================================
# CREATE AVAILABILITY TESTS
# ========================================

def test_create_weekly_rule(
    authenticated_client,
    services
):

    response = authenticated_client.post(
        "/availability/1/create",
        data=weekly_form()
    )

    assert response.status_code == 302

    services.create.assert_called_once_with(
        user_id=123,
        period_id=1,
        rule_kind="WEEKLY",
        start_local_time=time(8, 0),
        end_local_time=time(12, 0),
        specific_local_date=None,
        iso_weekday=1,
        valid_from_date=None,
        valid_to_date=None
    )


def test_create_specific_date_rule(
    authenticated_client,
    services
):

    response = authenticated_client.post(
        "/availability/1/create",
        data={
            "rule_kind": "ONE_DATE",
            "specific_local_date": "2026-12-10",
            "start_local_time": "14:00",
            "end_local_time": "17:30"
        }
    )

    assert response.status_code == 302

    services.create.assert_called_once_with(
        user_id=123,
        period_id=1,
        rule_kind="ONE_DATE",
        start_local_time=time(14, 0),
        end_local_time=time(17, 30),
        specific_local_date=date(2026, 12, 10),
        iso_weekday=None,
        valid_from_date=None,
        valid_to_date=None
    )


def test_create_weekly_date_range(
    authenticated_client,
    services
):

    data = weekly_form()

    data["valid_from_date"] = "2026-12-07"
    data["valid_to_date"] = "2026-12-14"

    response = authenticated_client.post(
        "/availability/1/create",
        data=data
    )

    assert response.status_code == 302

    arguments = services.create.call_args.kwargs

    assert arguments["valid_from_date"] == (
        date(2026, 12, 7)
    )

    assert arguments["valid_to_date"] == (
        date(2026, 12, 14)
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
def test_invalid_form_input(
    authenticated_client,
    services,
    field,
    value
):

    data = weekly_form()

    data[field] = value

    response = authenticated_client.post(
        "/availability/1/create",
        data=data
    )

    assert response.status_code == 302

    services.create.assert_not_called()


def test_past_specific_date_rejected(
    authenticated_client,
    services
):

    response = authenticated_client.post(
        "/availability/1/create",
        data={
            "rule_kind": "ONE_DATE",
            "specific_local_date": "2026-11-24",
            "start_local_time": "08:00",
            "end_local_time": "12:00"
        }
    )

    assert response.status_code == 302

    services.create.assert_not_called()


def test_create_service_validation(
    authenticated_client,
    services
):

    services.create.side_effect = ValueError(
        "Invalid availability."
    )

    response = authenticated_client.post(
        "/availability/1/create",
        data=weekly_form()
    )

    assert response.status_code == 302

    with authenticated_client.session_transaction() as session:

        messages = session.get("_flashes", [])

        assert any(
            category == "error"
            for category, message in messages
        )


# ========================================
# ENABLE AND DISABLE TESTS
# ========================================

@pytest.mark.parametrize(
    "status, expected",
    [
        ("true", True),
        ("false", False)
    ]
)
def test_update_rule_status(
    authenticated_client,
    services,
    status,
    expected
):

    response = authenticated_client.post(
        "/availability/1/rules/5/status",
        data={"is_enabled": status}
    )

    assert response.status_code == 302

    services.status.assert_called_once_with(
        user_id=123,
        period_id=1,
        rule_id=5,
        is_enabled=expected
    )


def test_invalid_rule_status(
    authenticated_client,
    services
):

    response = authenticated_client.post(
        "/availability/1/rules/5/status",
        data={"is_enabled": "invalid"}
    )

    assert response.status_code == 400

    services.status.assert_not_called()


def test_status_service_validation(
    authenticated_client,
    services
):

    services.status.side_effect = ValueError(
        "Rule not found."
    )

    response = authenticated_client.post(
        "/availability/1/rules/5/status",
        data={"is_enabled": "false"}
    )

    assert response.status_code == 302


# ========================================
# DELETE AVAILABILITY TESTS
# ========================================

def test_delete_rule(
    authenticated_client,
    services
):

    response = authenticated_client.post(
        "/availability/1/rules/5/delete"
    )

    assert response.status_code == 302

    services.delete.assert_called_once_with(
        user_id=123,
        period_id=1,
        rule_id=5
    )


def test_delete_service_validation(
    authenticated_client,
    services
):

    services.delete.side_effect = ValueError(
        "Rule not found."
    )

    response = authenticated_client.post(
        "/availability/1/rules/5/delete"
    )

    assert response.status_code == 302


# ========================================
# OWNERSHIP PROTECTION
# ========================================

def test_unowned_availability_page(
    authenticated_client,
    services
):

    services.get_period.return_value = None

    response = authenticated_client.get(
        "/availability/99"
    )

    assert response.status_code == 404

    services.get_capacity.assert_not_called()


def test_unowned_create(
    authenticated_client,
    services
):

    services.get_period.return_value = None

    response = authenticated_client.post(
        "/availability/99/create",
        data=weekly_form()
    )

    assert response.status_code == 404

    services.create.assert_not_called()


def test_unowned_status_update(
    authenticated_client,
    services
):

    services.get_period.return_value = None

    response = authenticated_client.post(
        "/availability/99/rules/5/status",
        data={"is_enabled": "false"}
    )

    assert response.status_code == 404

    services.status.assert_not_called()


def test_unowned_delete(
    authenticated_client,
    services
):

    services.get_period.return_value = None

    response = authenticated_client.post(
        "/availability/99/rules/5/delete"
    )

    assert response.status_code == 404

    services.delete.assert_not_called()


# ========================================
# AUTHENTICATION PROTECTION
# ========================================

def test_login_required(client):

    response = client.get(
        "/availability/1"
    )

    assert response.status_code == 302

    assert "login" in response.headers["Location"]


# ========================================
# READ-ONLY PERIOD PROTECTION
# ========================================

@pytest.mark.parametrize(
    "status",
    ["ACTIVE", "CLOSED"]
)
def test_read_only_period_interface(
    authenticated_client,
    services,
    status
):

    services.period.period_status = status

    response = authenticated_client.get(
        "/availability/1"
    )

    assert response.status_code == 200

    assert b'id="availability-form"' not in response.data


# ========================================
# HTTP METHOD PROTECTION
# ========================================

def test_delete_requires_post(
    authenticated_client,
    services
):

    response = authenticated_client.get(
        "/availability/1/rules/5/delete"
    )

    assert response.status_code == 405

    services.delete.assert_not_called()
