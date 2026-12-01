
from datetime import datetime, timezone, timedelta
from uuid import uuid4

import pytest

from app import create_app
from app.extensions import db

from app.models.user import User
from app.models.auth_action_token import AuthActionToken

from app.services.registration_service import register_user

from app.services.password_reset_service import (
    create_password_reset_otp,
    verify_password_reset_otp,
    reset_password
)

from app.services.otp_service import verify_otp

from app.services.login_service import authenticate_user

from app.services.session_service import (
    create_authenticated_session,
    get_authenticated_user
)




@pytest.fixture
def app():

    app = create_app()
    app.config["TESTING"] = True

    with app.app_context():
        yield app


@pytest.fixture
def user(app):

    email = f"reset-{uuid4().hex}@example.com"

    account = register_user(
        "Password Reset Test",
        email,
        "StudyWise@Test2026!"
    )

    account.email_verified_at_utc = datetime.now(
        timezone.utc
    ).replace(tzinfo=None)

    db.session.commit()

    user_id = account.user_id

    yield account

    db.session.rollback()

    account = db.session.get(User, user_id)

    if account is not None:
        db.session.delete(account)
        db.session.commit()


def get_latest_token(user_id):

    return (
        AuthActionToken.query
        .filter_by(
            user_id=user_id,
            purpose="RESET_PASSWORD"
        )
        .order_by(
            AuthActionToken.token_id.desc()
        )
        .first()
    )


def test_generate_recovery_otp(user):

    result = create_password_reset_otp(user.email)

    assert result is not None
    assert result["user_id"] == user.user_id
    assert result["email"] == user.email
    assert len(result["otp"]) == 6
    assert result["otp"].isdigit()


def test_recovery_otp_secure_storage(user):

    result = create_password_reset_otp(user.email)

    token = get_latest_token(user.user_id)

    context = (
        f"{user.user_id}:"
        f"{token.token_id}:"
        "RESET_PASSWORD"
    )

    assert token.token_hash != result["otp"]

    assert verify_otp(
        result["otp"],
        token.token_hash,
        context
    )


def test_recovery_otp_expiration(user):

    create_password_reset_otp(user.email)

    token = get_latest_token(user.user_id)

    duration = (
        token.expires_at_utc - token.created_at_utc
    ).total_seconds()

    assert duration == 300


def test_unknown_account(app):

    result = create_password_reset_otp(
        f"unknown-{uuid4().hex}@example.com"
    )

    assert result is None


def test_unverified_account(user):

    user.email_verified_at_utc = None
    db.session.commit()

    assert create_password_reset_otp(
        user.email
    ) is None


def test_suspended_account(user):

    user.account_status = "SUSPENDED"
    db.session.commit()

    assert create_password_reset_otp(
        user.email
    ) is None


def test_closed_account(user):

    user.account_status = "CLOSED"
    db.session.commit()

    assert create_password_reset_otp(
        user.email
    ) is None


def test_recovery_cooldown(user):

    first_result = create_password_reset_otp(
        user.email
    )

    second_result = create_password_reset_otp(
        user.email
    )

    assert first_result is not None
    assert second_result is None


def test_previous_recovery_token_invalidated(user):

    create_password_reset_otp(user.email)

    old_token = get_latest_token(user.user_id)

    old_token_id = old_token.token_id

    old_token.created_at_utc -= timedelta(seconds=61)

    db.session.commit()

    result = create_password_reset_otp(user.email)

    assert result is not None

    old_token = db.session.get(
        AuthActionToken,
        old_token_id
    )

    new_token = get_latest_token(user.user_id)

    assert old_token.consumed_at_utc is not None
    assert new_token.token_id != old_token_id
    assert new_token.consumed_at_utc is None


def test_initial_failed_attempts(user):

    create_password_reset_otp(user.email)

    token = get_latest_token(user.user_id)

    assert token.failed_attempts == 0





def test_correct_recovery_otp(user):

    result = create_password_reset_otp(user.email)

    assert verify_password_reset_otp(
        user.email,
        result["otp"]
    ) is True


def test_incorrect_recovery_otp(user):

    result = create_password_reset_otp(user.email)

    wrong_otp = (
        "000000"
        if result["otp"] != "000000"
        else "111111"
    )

    assert verify_password_reset_otp(
        user.email,
        wrong_otp
    ) is False

    token = get_latest_token(user.user_id)

    assert token.failed_attempts == 1


def test_expired_recovery_otp(user):

    result = create_password_reset_otp(user.email)

    token = get_latest_token(user.user_id)

    token.expires_at_utc = datetime.now(
        timezone.utc
    ).replace(tzinfo=None) - timedelta(seconds=1)

    db.session.commit()

    assert verify_password_reset_otp(
        user.email,
        result["otp"]
    ) is False


def test_recovery_otp_attempt_limit(user):

    result = create_password_reset_otp(user.email)

    wrong_otp = (
        "000000"
        if result["otp"] != "000000"
        else "111111"
    )

    for _ in range(5):

        assert verify_password_reset_otp(
            user.email,
            wrong_otp
        ) is False

    token = get_latest_token(user.user_id)

    assert token.failed_attempts == 5

    assert verify_password_reset_otp(
        user.email,
        result["otp"]
    ) is False


def test_consumed_recovery_otp(user):

    result = create_password_reset_otp(user.email)

    token = get_latest_token(user.user_id)

    token.consumed_at_utc = datetime.now(
        timezone.utc
    ).replace(tzinfo=None)

    db.session.commit()

    assert verify_password_reset_otp(
        user.email,
        result["otp"]
    ) is False


def test_unknown_recovery_account(app):

    assert verify_password_reset_otp(
        f"unknown-{uuid4().hex}@example.com",
        "123456"
    ) is False


def test_missing_recovery_token(user):

    assert verify_password_reset_otp(
        user.email,
        "123456"
    ) is False


@pytest.mark.parametrize(
    "invalid_otp",
    ["", "12345", "1234567", "abcdef"]
)
def test_invalid_recovery_otp_format(
    user,
    invalid_otp
):

    assert verify_password_reset_otp(
        user.email,
        invalid_otp
    ) is False


def test_recovery_otp_not_consumed_on_verification(user):

    result = create_password_reset_otp(user.email)

    assert verify_password_reset_otp(
        user.email,
        result["otp"]
    ) is True

    token = get_latest_token(user.user_id)

    assert token.consumed_at_utc is None


def test_suspended_account_recovery_verification(user):

    result = create_password_reset_otp(user.email)

    user.account_status = "SUSPENDED"

    db.session.commit()

    assert verify_password_reset_otp(
        user.email,
        result["otp"]
    ) is False


def test_recovery_email_normalisation(user):

    result = create_password_reset_otp(user.email)

    assert verify_password_reset_otp(
        f"  {user.email.upper()}  ",
        result["otp"]
    ) is True




OLD_PASSWORD = "StudyWise@Test2026!"
NEW_PASSWORD = "StudyWise@NewPassword2026!"


def test_successful_password_reset(user):

    result = create_password_reset_otp(user.email)

    assert reset_password(
        user.email,
        result["otp"],
        NEW_PASSWORD
    ) is True


def test_old_password_rejected(user):

    result = create_password_reset_otp(user.email)

    assert reset_password(
        user.email,
        result["otp"],
        NEW_PASSWORD
    ) is True

    assert authenticate_user(
        user.email,
        OLD_PASSWORD
    ) is None


def test_new_password_accepted(user):

    result = create_password_reset_otp(user.email)

    assert reset_password(
        user.email,
        result["otp"],
        NEW_PASSWORD
    ) is True

    assert authenticate_user(
        user.email,
        NEW_PASSWORD
    ) is not None


def test_reset_increases_session_version(user):

    previous_version = user.session_version

    result = create_password_reset_otp(user.email)

    assert reset_password(
        user.email,
        result["otp"],
        NEW_PASSWORD
    ) is True

    assert user.session_version == previous_version + 1


def test_reset_consumes_token(user):

    result = create_password_reset_otp(user.email)

    assert reset_password(
        user.email,
        result["otp"],
        NEW_PASSWORD
    ) is True

    token = get_latest_token(user.user_id)

    assert token.consumed_at_utc is not None


def test_recovery_token_cannot_be_reused(user):

    result = create_password_reset_otp(user.email)

    assert reset_password(
        user.email,
        result["otp"],
        NEW_PASSWORD
    ) is True

    assert reset_password(
        user.email,
        result["otp"],
        "AnotherPassword2026!"
    ) is False


def test_reset_with_incorrect_otp(user):

    result = create_password_reset_otp(user.email)

    wrong_otp = (
        "000000"
        if result["otp"] != "000000"
        else "111111"
    )

    assert reset_password(
        user.email,
        wrong_otp,
        NEW_PASSWORD
    ) is False

    token = get_latest_token(user.user_id)

    assert token.failed_attempts == 1

    assert authenticate_user(
        user.email,
        OLD_PASSWORD
    ) is not None


def test_reset_with_expired_otp(user):

    result = create_password_reset_otp(user.email)

    token = get_latest_token(user.user_id)

    token.expires_at_utc = datetime.now(
        timezone.utc
    ).replace(tzinfo=None) - timedelta(seconds=1)

    db.session.commit()

    assert reset_password(
        user.email,
        result["otp"],
        NEW_PASSWORD
    ) is False


@pytest.mark.parametrize(
    "invalid_password",
    ["", "short", "A" * 129]
)
def test_reset_invalid_password(user, invalid_password):

    result = create_password_reset_otp(user.email)

    assert reset_password(
        user.email,
        result["otp"],
        invalid_password
    ) is False


def test_reset_attempt_limit(user):

    result = create_password_reset_otp(user.email)

    token = get_latest_token(user.user_id)

    token.failed_attempts = 5

    db.session.commit()

    assert reset_password(
        user.email,
        result["otp"],
        NEW_PASSWORD
    ) is False


def test_reset_suspended_account(user):

    result = create_password_reset_otp(user.email)

    user.account_status = "SUSPENDED"

    db.session.commit()

    assert reset_password(
        user.email,
        result["otp"],
        NEW_PASSWORD
    ) is False


def test_password_reset_invalidates_old_session(app, user):

    with app.test_request_context():

        create_authenticated_session(user)

        assert get_authenticated_user() is not None

        result = create_password_reset_otp(user.email)

        assert reset_password(
            user.email,
            result["otp"],
            NEW_PASSWORD
        ) is True

        assert get_authenticated_user() is None


def test_new_session_after_password_reset(app, user):

    result = create_password_reset_otp(user.email)

    assert reset_password(
        user.email,
        result["otp"],
        NEW_PASSWORD
    ) is True

    with app.test_request_context():

        authenticated_user = authenticate_user(
            user.email,
            NEW_PASSWORD
        )

        assert authenticated_user is not None

        create_authenticated_session(
            authenticated_user
        )

        assert get_authenticated_user() is not None
