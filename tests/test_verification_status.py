
from datetime import datetime, timezone, timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app import create_app

from app.models.auth_action_token import AuthActionToken

from app.services.verification_status_service import (
    get_resend_remaining_seconds
)


@pytest.fixture
def app():

    app = create_app()
    app.config["TESTING"] = True

    with app.app_context():
        yield app


def mock_latest_token(monkeypatch, age_seconds=None):

    if age_seconds is None:

        token = None

    else:

        current_time = datetime.now(
            timezone.utc
        ).replace(tzinfo=None)

        token = SimpleNamespace(
            created_at_utc=current_time - timedelta(
                seconds=age_seconds
            )
        )

    query = Mock()

    query.filter_by.return_value = query
    query.order_by.return_value = query
    query.first.return_value = token

    monkeypatch.setattr(
        AuthActionToken,
        "query",
        query
    )


def test_no_previous_otp(app, monkeypatch):

    mock_latest_token(monkeypatch)

    assert get_resend_remaining_seconds(123) == 0


def test_new_otp_countdown(app, monkeypatch):

    mock_latest_token(monkeypatch, 0)

    remaining = get_resend_remaining_seconds(123)

    assert 59 <= remaining <= 60


def test_partial_cooldown(app, monkeypatch):

    mock_latest_token(monkeypatch, 20)

    remaining = get_resend_remaining_seconds(123)

    assert 39 <= remaining <= 40


def test_completed_cooldown(app, monkeypatch):

    mock_latest_token(monkeypatch, 60)

    assert get_resend_remaining_seconds(123) == 0


def test_old_otp(app, monkeypatch):

    mock_latest_token(monkeypatch, 300)

    assert get_resend_remaining_seconds(123) == 0


def test_future_timestamp(app, monkeypatch):

    mock_latest_token(monkeypatch, -10)

    assert get_resend_remaining_seconds(123) == 60
