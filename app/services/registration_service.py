import re
from uuid import uuid4
from datetime import datetime, timezone

from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models.user import User
from app.models.auth_identity import AuthIdentity
from app.services.password_service import hash_password


def register_user(display_name, email, password):

    display_name = display_name.strip()
    email = email.strip().lower()

    # Validate name
    if not display_name or len(display_name) > 160:
        raise ValueError("Enter a valid name.")

    # Validate email
    if len(email) > 254 or not re.fullmatch(
        r"[^@\s]+@[^@\s]+\.[^@\s]+", email
    ):
        raise ValueError("Enter a valid email address.")

    # Validate password
    if not 12 <= len(password) <= 128:
        raise ValueError(
            "Password must contain 12 to 128 characters."
        )

    # Check existing account
    if User.query.filter_by(email=email).first():
        raise ValueError("Email is already registered.")

    now = datetime.now(timezone.utc).replace(tzinfo=None)

    try:
        user = User(
            public_id=str(uuid4()),
            display_name=display_name,
            email=email,
            created_at_utc=now,
            updated_at_utc=now
        )

        db.session.add(user)
        db.session.flush()

        identity = AuthIdentity(
            user_id=user.user_id,
            provider_code="PASSWORD",
            password_hash=hash_password(password),
            created_at_utc=now
        )

        db.session.add(identity)
        db.session.commit()

        return user

    except IntegrityError:
        db.session.rollback()
        raise ValueError("Account could not be created.")

    except Exception:
        db.session.rollback()
        raise