
import smtplib
import logging

from app.extensions import db
from app.models.user import User
from app.services.registration_service import register_user
from app.services.email_verification_service import create_email_otp
from app.services.notification_service import send_verification_email

logger = logging.getLogger(__name__)


def deliver_verification_email(email, otp):
    try:
        send_verification_email(email, otp)
        return True

    except (smtplib.SMTPException, OSError):
        logger.warning("Verification email delivery failed.")
        return False


def register_account(display_name, email, password):
    user = register_user(display_name, email, password)

    user_id = user.user_id
    email = user.email

    otp = create_email_otp(user_id)

    deliver_verification_email(email, otp)

    return user_id


def resend_verification_email(user_id):
    user = db.session.get(User, user_id)

    if user is None:
        raise ValueError("Account not found.")

    email = user.email
    otp = create_email_otp(user_id)

    return deliver_verification_email(email, otp)
