
import pytest
import smtplib

from uuid import uuid4
from unittest.mock import patch
from datetime import datetime, timedelta, timezone

from app import create_app
from app.extensions import db
from app.models.user import User
from app.models.auth_action_token import AuthActionToken
from app.services.account_service import (
    register_account,
    resend_verification_email
)
from app.services.email_verification_service import verify_email_otp


@pytest.fixture
def recovery_context():
    app = create_app()
    email = f"recovery-{uuid4().hex}@example.com"

    with app.app_context():
        try:
            yield email
        finally:
            db.session.rollback()

            user = User.query.filter_by(email=email).first()

            if user:
                db.session.delete(user)
                db.session.commit()

            db.session.remove()


def test_email_failure_preserves_account(recovery_context):

    with patch(
        "app.services.account_service.send_verification_email",
        side_effect=smtplib.SMTPException("Test failure")
    ):
        user_id = register_account(
            "Test Student",
            recovery_context,
            "TestPassword123!"
        )

    user = db.session.get(User, user_id)

    assert user is not None
    assert user.email_verified_at_utc is None


def test_email_resend_recovery(recovery_context):

    with patch(
        "app.services.account_service.send_verification_email",
        side_effect=smtplib.SMTPException("Test failure")
    ):
        user_id = register_account(
            "Test Student",
            recovery_context,
            "TestPassword123!"
        )

    token = AuthActionToken.query.filter_by(
        user_id=user_id,
        purpose="VERIFY_EMAIL"
    ).one()

    old_token_id = token.token_id

    # Simulate the resend cooldown having passed
    token.created_at_utc = (
        datetime.now(timezone.utc).replace(tzinfo=None)
        - timedelta(seconds=61)
    )

    db.session.commit()

    with patch(
        "app.services.account_service.send_verification_email"
    ) as mock_email:

        assert resend_verification_email(user_id)

        mock_email.assert_called_once()

        recipient, otp = mock_email.call_args.args

        assert recipient == recovery_context

        old_token = db.session.get(
            AuthActionToken, old_token_id
        )

        assert old_token.consumed_at_utc is not None

        assert verify_email_otp(user_id, otp)
