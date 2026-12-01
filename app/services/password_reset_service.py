
import secrets
import logging
import smtplib
import re
from app.services.password_service import hash_password

from app.services.notification_service import (
    send_password_reset_email
)

from datetime import datetime, timezone, timedelta
from sqlalchemy import select

from app.extensions import db

from app.models.user import User
from app.models.auth_identity import AuthIdentity
from app.models.auth_action_token import AuthActionToken

from app.services.otp_service import generate_otp, hash_otp


RESET_OTP_EXPIRY_MINUTES = 5
RESET_OTP_COOLDOWN_SECONDS = 60


def create_password_reset_otp(email):

    email = email.strip().lower()

    if not email or len(email) > 254:
        return None

    try:

        current_time = datetime.now(
            timezone.utc
        ).replace(tzinfo=None)

        # Find and lock the student account

        user = db.session.execute(
            select(User)
            .where(User.email == email)
            .with_for_update()
        ).scalar_one_or_none()

        # Check account eligibility

        if (
            user is None
            or user.account_status != "ACTIVE"
            or user.email_verified_at_utc is None
        ):

            db.session.rollback()
            return None

        identity = AuthIdentity.query.filter_by(
            user_id=user.user_id,
            provider_code="PASSWORD"
        ).first()

        if identity is None or not identity.password_hash:

            db.session.rollback()
            return None

        # Check recovery request cooldown

        latest_token = (
            AuthActionToken.query
            .filter_by(
                user_id=user.user_id,
                purpose="RESET_PASSWORD"
            )
            .order_by(
                AuthActionToken.created_at_utc.desc(),
                AuthActionToken.token_id.desc()
            )
            .first()
        )

        if latest_token is not None:

            elapsed_seconds = (
                current_time - latest_token.created_at_utc
            ).total_seconds()

            if elapsed_seconds < RESET_OTP_COOLDOWN_SECONDS:

                db.session.rollback()
                return None

        # Invalidate previous recovery codes

        previous_tokens = AuthActionToken.query.filter_by(
            user_id=user.user_id,
            purpose="RESET_PASSWORD",
            consumed_at_utc=None
        ).all()

        for token in previous_tokens:

            token.consumed_at_utc = current_time

        # Generate a new recovery OTP

        otp = generate_otp()

        reset_token = AuthActionToken(
            user_id=user.user_id,
            token_hash=secrets.token_hex(32),
            purpose="RESET_PASSWORD",
            expires_at_utc=current_time + timedelta(
                minutes=RESET_OTP_EXPIRY_MINUTES
            ),
            created_at_utc=current_time,
            failed_attempts=0
        )

        db.session.add(reset_token)
        db.session.flush()

        context = (
            f"{user.user_id}:"
            f"{reset_token.token_id}:"
            "RESET_PASSWORD"
        )

        reset_token.token_hash = hash_otp(
            otp,
            context
        )

        result = {
            "user_id": user.user_id,
            "email": user.email,
            "otp": otp
        }

        db.session.commit()

        return result

    except Exception:

        db.session.rollback()
        raise




logger = logging.getLogger(__name__)


def request_password_reset(email):

    result = create_password_reset_otp(email)

    if result is None:
        return

    try:

        send_password_reset_email(
            result["email"],
            result["otp"]
        )

    except (smtplib.SMTPException, OSError):

        logger.warning(
            "Password recovery email delivery failed."
        )




def verify_password_reset_otp(email, otp):

    email = email.strip().lower()
    otp = otp.strip()

    if not email or len(email) > 254:
        return False

    if not re.fullmatch(r"[0-9]{6}", otp):
        return False

    try:

        # Find and lock the account

        user = db.session.execute(
            select(User)
            .where(User.email == email)
            .with_for_update()
        ).scalar_one_or_none()

        if (
            user is None
            or user.account_status != "ACTIVE"
            or user.email_verified_at_utc is None
        ):

            db.session.rollback()
            return False

        current_time = datetime.now(
            timezone.utc
        ).replace(tzinfo=None)

        # Retrieve latest unused recovery token

        token = (
            AuthActionToken.query
            .filter_by(
                user_id=user.user_id,
                purpose="RESET_PASSWORD",
                consumed_at_utc=None
            )
            .order_by(
                AuthActionToken.created_at_utc.desc(),
                AuthActionToken.token_id.desc()
            )
            .first()
        )

        # Check token validity

        if (
            token is None
            or token.expires_at_utc <= current_time
            or token.failed_attempts >= 5
        ):

            db.session.rollback()
            return False

        context = (
            f"{user.user_id}:"
            f"{token.token_id}:"
            "RESET_PASSWORD"
        )

        submitted_hash = hash_otp(otp, context)

        # Securely compare OTP hashes

        if not secrets.compare_digest(
            submitted_hash,
            token.token_hash
        ):

            token.failed_attempts += 1

            db.session.commit()

            return False

        # Confirm code validity without consuming it.
        # Final password replacement must revalidate
        # and consume the token atomically.

        db.session.rollback()

        return True

    except Exception:

        db.session.rollback()
        raise




def reset_password(email, otp, new_password):

    email = email.strip().lower()
    otp = otp.strip()

    # Validate submitted information

    if not email or len(email) > 254:
        return False

    if not re.fullmatch(r"[0-9]{6}", otp):
        return False

    if not 12 <= len(new_password) <= 128:
        return False

    try:

        # Find and lock the student account

        user = db.session.execute(
            select(User)
            .where(User.email == email)
            .with_for_update()
        ).scalar_one_or_none()

        if (
            user is None
            or user.account_status != "ACTIVE"
            or user.email_verified_at_utc is None
        ):

            db.session.rollback()
            return False

        # Retrieve latest unused recovery token

        token = (
            AuthActionToken.query
            .filter_by(
                user_id=user.user_id,
                purpose="RESET_PASSWORD",
                consumed_at_utc=None
            )
            .order_by(
                AuthActionToken.created_at_utc.desc(),
                AuthActionToken.token_id.desc()
            )
            .first()
        )

        current_time = datetime.now(
            timezone.utc
        ).replace(tzinfo=None)

        # Validate recovery token

        if (
            token is None
            or token.expires_at_utc <= current_time
            or token.failed_attempts >= 5
        ):

            db.session.rollback()
            return False

        context = (
            f"{user.user_id}:"
            f"{token.token_id}:"
            "RESET_PASSWORD"
        )

        submitted_hash = hash_otp(otp, context)

        if not secrets.compare_digest(
            submitted_hash,
            token.token_hash
        ):

            token.failed_attempts += 1

            db.session.commit()

            return False

        # Retrieve password authentication identity

        identity = AuthIdentity.query.filter_by(
            user_id=user.user_id,
            provider_code="PASSWORD"
        ).first()

        if identity is None or not identity.password_hash:

            db.session.rollback()
            return False

        # Securely replace the password

        identity.password_hash = hash_password(
            new_password
        )

        # Invalidate previous authenticated sessions

        user.session_version += 1

        # Consume all unused password recovery tokens

        active_tokens = AuthActionToken.query.filter_by(
            user_id=user.user_id,
            purpose="RESET_PASSWORD",
            consumed_at_utc=None
        ).all()

        for active_token in active_tokens:

            active_token.consumed_at_utc = current_time

        # Commit all security changes together

        db.session.commit()

        return True

    except Exception:

        db.session.rollback()
        raise
