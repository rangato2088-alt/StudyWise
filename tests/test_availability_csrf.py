
from unittest.mock import Mock

import pytest

from app import create_app

import app.routes.availability as availability_routes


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
# MOCK DATABASE MUTATION SERVICES
# ========================================

@pytest.fixture
def mutation_services(monkeypatch):

    create_rule = Mock()

    update_status = Mock()

    delete_rule = Mock()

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

    return (
        create_rule,
        update_status,
        delete_rule
    )


# ========================================
# PROTECTED AVAILABILITY ENDPOINTS
# ========================================

PROTECTED_ENDPOINTS = [

    (
        "/availability/1/create",
        {
            "rule_kind": "WEEKLY",
            "iso_weekday": "1",
            "start_local_time": "08:00",
            "end_local_time": "12:00"
        }
    ),

    (
        "/availability/1/rules/5/status",
        {
            "is_enabled": "false"
        }
    ),

    (
        "/availability/1/rules/5/delete",
        {}
    )

]


# ========================================
# MISSING CSRF TOKEN TESTS
# ========================================

@pytest.mark.parametrize(
    "url, form_data",
    PROTECTED_ENDPOINTS
)
def test_missing_csrf_token_rejected(
    client,
    mutation_services,
    url,
    form_data
):

    response = client.post(
        url,
        data=form_data.copy()
    )

    assert response.status_code == 400

    assert b"CSRF" in response.data

    for service in mutation_services:

        service.assert_not_called()


# ========================================
# INVALID CSRF TOKEN TESTS
# ========================================

@pytest.mark.parametrize(
    "url, form_data",
    PROTECTED_ENDPOINTS
)
def test_invalid_csrf_token_rejected(
    client,
    mutation_services,
    url,
    form_data
):

    data = form_data.copy()

    data["csrf_token"] = "invalid-csrf-token"

    response = client.post(
        url,
        data=data
    )

    assert response.status_code == 400

    assert b"CSRF" in response.data

    for service in mutation_services:

        service.assert_not_called()


# ========================================
# GET METHOD PROTECTION
# ========================================

@pytest.mark.parametrize(
    "url, form_data",
    PROTECTED_ENDPOINTS
)
def test_mutation_requires_post(
    client,
    mutation_services,
    url,
    form_data
):

    response = client.get(url)

    assert response.status_code == 405

    for service in mutation_services:

        service.assert_not_called()
