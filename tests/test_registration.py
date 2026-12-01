import pytest
from uuid import uuid4

from app import create_app
from app.extensions import db
from app.models.user import User
from app.models.auth_identity import AuthIdentity
from app.services.registration_service import register_user
from app.services.password_service import verify_password


@pytest.fixture
def app_context():
    app = create_app()
    email = f"test-{uuid4().hex}@example.com"

    with app.app_context():
        try:
            yield email
        finally:
            # Remove temporary test account
            db.session.rollback()
            user = User.query.filter_by(email=email).first()

            if user:
                db.session.delete(user)
                db.session.commit()

            db.session.remove()


def test_successful_registration(app_context):
    user = register_user(
        "Test Student",
        app_context,
        "TestPassword123!"
    )

    assert user.user_id is not None
    assert user.email == app_context
    assert user.email_verified_at_utc is None

    identity = AuthIdentity.query.filter_by(
        user_id=user.user_id,
        provider_code="PASSWORD"
    ).one()

    assert verify_password(
        identity.password_hash,
        "TestPassword123!"
    )


def test_duplicate_email(app_context):
    register_user(
        "Test Student",
        app_context,
        "TestPassword123!"
    )

    with pytest.raises(ValueError):
        register_user(
            "Another Student",
            app_context,
            "TestPassword123!"
        )


def test_invalid_email(app_context):
    with pytest.raises(ValueError):
        register_user(
            "Test Student",
            "invalid-email",
            "TestPassword123!"
        )


def test_weak_password(app_context):
    with pytest.raises(ValueError):
        register_user(
            "Test Student",
            app_context,
            "123"
        )


def test_empty_name(app_context):
    with pytest.raises(ValueError):
        register_user(
            "",
            app_context,
            "TestPassword123!"
        )