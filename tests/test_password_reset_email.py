
import smtplib

from unittest.mock import Mock

import pytest

from app.services.password_reset_service import (
    request_password_reset
)


@pytest.fixture
def mock_services(monkeypatch):

    generate = Mock(
        return_value={
            "user_id": 123,
            "email": "student@example.com",
            "otp": "123456"
        }
    )

    send = Mock()

    monkeypatch.setattr(
        "app.services.password_reset_service.create_password_reset_otp",
        generate
    )

    monkeypatch.setattr(
        "app.services.password_reset_service.send_password_reset_email",
        send
    )

    return generate, send


def test_recovery_email_sent(mock_services):

    generate, send = mock_services

    request_password_reset("student@example.com")

    generate.assert_called_once_with(
        "student@example.com"
    )

    send.assert_called_once_with(
        "student@example.com",
        "123456"
    )


def test_ineligible_account_no_email(mock_services):

    generate, send = mock_services

    generate.return_value = None

    request_password_reset("unknown@example.com")

    send.assert_not_called()


def test_recovery_response_is_generic(mock_services):

    generate, send = mock_services

    valid_result = request_password_reset(
        "student@example.com"
    )

    generate.return_value = None

    invalid_result = request_password_reset(
        "unknown@example.com"
    )

    assert valid_result is None
    assert invalid_result is None


def test_smtp_failure_handled(mock_services):

    generate, send = mock_services

    send.side_effect = smtplib.SMTPException(
        "Email delivery failed"
    )

    result = request_password_reset(
        "student@example.com"
    )

    assert result is None


def test_network_failure_handled(mock_services):

    generate, send = mock_services

    send.side_effect = OSError(
        "Network unavailable"
    )

    result = request_password_reset(
        "student@example.com"
    )

    assert result is None
