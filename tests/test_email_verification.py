
import pytest
from uuid import uuid4
from datetime import datetime, timedelta, timezone

from app import create_app
from app.extensions import db
from app.models.user import User
from app.models.auth_action_token import AuthActionToken
from app.services.registration_service import register_user
from app.services.email_verification_service import (
    create_email_otp,
    verify_email_otp
)


@pytest.fixture
def test_user():
    app = create_app()
    email = f"otp-test-{uuid4().hex}@example.com"

    with app.app_context():
        try:
            user = register_user(
                "OTP Test Student",
                email,
                "TestPassword123!"
            )

            yield user.user_id

        finally:
            db.session.rollback()

            user = User.query.filter_by(email=email).first()

            if user:
                db.session.delete(user)
                db.session.commit()

            db.session.remove()


def test_otp_creation(test_user):
    otp = create_email_otp(test_user)

    token = AuthActionToken.query.filter_by(
        user_id=test_user
    ).one()

    assert len(otp) == 6
    assert token.token_hash != otp
    assert token.failed_attempts == 0


def test_successful_verification(test_user):
    otp = create_email_otp(test_user)

    assert verify_email_otp(test_user, otp)

    user = db.session.get(User, test_user)

    assert user.email_verified_at_utc is not None


def test_incorrect_otp(test_user):
    otp = create_email_otp(test_user)
    wrong = "000000" if otp != "000000" else "111111"

    assert not verify_email_otp(test_user, wrong)

    token = AuthActionToken.query.filter_by(
        user_id=test_user
    ).one()

    assert token.failed_attempts == 1


def test_expired_otp(test_user):
    otp = create_email_otp(test_user)

    token = AuthActionToken.query.filter_by(
        user_id=test_user
    ).one()

    token.expires_at_utc = (
        datetime.now(timezone.utc).replace(tzinfo=None)
        - timedelta(minutes=1)
    )

    db.session.commit()

    assert not verify_email_otp(test_user, otp)


def test_otp_reuse(test_user):
    otp = create_email_otp(test_user)

    assert verify_email_otp(test_user, otp)
    assert not verify_email_otp(test_user, otp)


def test_maximum_attempts(test_user):
    otp = create_email_otp(test_user)
    wrong = "000000" if otp != "000000" else "111111"

    for _ in range(5):
        assert not verify_email_otp(test_user, wrong)

    assert not verify_email_otp(test_user, otp)


def test_resend_cooldown(test_user):
    create_email_otp(test_user)

    with pytest.raises(ValueError, match="Wait 60 seconds"):
        create_email_otp(test_user)
