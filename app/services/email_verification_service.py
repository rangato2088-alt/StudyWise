
from datetime import datetime, timedelta, timezone
from secrets import token_hex

from sqlalchemy import select

from app.extensions import db
from app.models.user import User
from app.models.auth_action_token import AuthActionToken
from app.services.otp_service import (
    generate_otp,
    hash_otp,
    verify_otp
)


def create_email_otp(user_id):
    try:
        user = db.session.execute(
            select(User)
            .where(User.user_id == user_id)
            .with_for_update()
        ).scalar_one_or_none()

        if user is None:
            raise ValueError("Account not found.")

        if user.account_status != "ACTIVE":
            raise ValueError("Account is not active.")

        if user.email_verified_at_utc is not None:
            raise ValueError("Email already verified.")

        now = datetime.now(timezone.utc).replace(tzinfo=None)

        tokens = AuthActionToken.query.filter_by(
            user_id=user_id,
            purpose="VERIFY_EMAIL"
        )

        latest = tokens.order_by(
            AuthActionToken.token_id.desc()
        ).first()

        if latest and now < latest.created_at_utc + timedelta(seconds=60):
            raise ValueError(
                "Wait 60 seconds before requesting another OTP."
            )

        tokens.filter(
            AuthActionToken.consumed_at_utc.is_(None)
        ).update({"consumed_at_utc": now})

        otp = generate_otp()

        token = AuthActionToken(
            user_id=user_id,
            token_hash=token_hex(32),
            purpose="VERIFY_EMAIL",
            expires_at_utc=now + timedelta(minutes=5),
            created_at_utc=now,
            failed_attempts=0
        )

        db.session.add(token)
        db.session.flush()

        context = f"{user_id}:{token.token_id}:VERIFY_EMAIL"
        token.token_hash = hash_otp(otp, context)

        db.session.commit()

        return otp

    except Exception:
        db.session.rollback()
        raise


def verify_email_otp(user_id, otp):
    try:
        user = db.session.execute(
            select(User)
            .where(User.user_id == user_id)
            .with_for_update()
        ).scalar_one_or_none()

        if (
            user is None
            or user.account_status != "ACTIVE"
            or user.email_verified_at_utc is not None
        ):
            db.session.rollback()
            return False

        now = datetime.now(timezone.utc).replace(tzinfo=None)

        token = AuthActionToken.query.filter_by(
            user_id=user_id,
            purpose="VERIFY_EMAIL",
            consumed_at_utc=None
        ).order_by(
            AuthActionToken.token_id.desc()
        ).first()

        if (
            token is None
            or token.expires_at_utc <= now
            or token.failed_attempts >= 5
        ):
            db.session.rollback()
            return False

        context = f"{user_id}:{token.token_id}:VERIFY_EMAIL"

        if not verify_otp(otp, token.token_hash, context):
            token.failed_attempts += 1
            db.session.commit()
            return False

        user.email_verified_at_utc = now
        token.consumed_at_utc = now

        db.session.commit()

        return True

    except Exception:
        db.session.rollback()
        raise
