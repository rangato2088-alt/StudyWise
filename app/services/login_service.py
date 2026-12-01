
from app.models.user import User
from app.models.auth_identity import AuthIdentity

from werkzeug.security import (
    generate_password_hash,
    check_password_hash
)


# Reduce timing differences for nonexistent accounts

DUMMY_PASSWORD_HASH = generate_password_hash(
    "studywise-dummy-password",
    method="scrypt"
)


def authenticate_user(email, password):

    email = email.strip().lower()

    # Validate credentials

    if not email or not password:
        return None

    if len(email) > 254 or len(password) > 128:
        return None

    # Find student account

    user = User.query.filter_by(
        email=email
    ).first()

    if user is None:

        check_password_hash(
            DUMMY_PASSWORD_HASH,
            password
        )

        return None

    # Find password authentication identity

    identity = AuthIdentity.query.filter_by(
        user_id=user.user_id,
        provider_code="PASSWORD"
    ).first()

    if identity is None or not identity.password_hash:

        check_password_hash(
            DUMMY_PASSWORD_HASH,
            password
        )

        return None

    # Verify password

    if not check_password_hash(
        identity.password_hash,
        password
    ):
        return None

    # Block inactive accounts

    if user.account_status != "ACTIVE":
        return None

    # Return authenticated identity
    # Email verification must be checked by the login route.

    return user
