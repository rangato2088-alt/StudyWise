from uuid import uuid4
from unittest.mock import patch

from app import create_app
from app.extensions import db
from app.models.user import User
from app.models.auth_action_token import AuthActionToken
from app.services.account_service import register_account
from app.services.email_verification_service import verify_email_otp


def test_complete_registration():
    app = create_app()
    email = f"account-test-{uuid4().hex}@example.com"

    with app.app_context():
        try:
            with patch(
                "app.services.account_service.send_verification_email"
            ) as mock_email:

                user_id = register_account(
                    "Test Student",
                    email,
                    "TestPassword123!"
                )

                user = db.session.get(User, user_id)

                assert user is not None
                assert user.email == email
                assert user.email_verified_at_utc is None

                mock_email.assert_called_once()

                recipient, otp = mock_email.call_args.args

                assert recipient == email
                assert len(otp) == 6

                token = AuthActionToken.query.filter_by(
                    user_id=user_id,
                    purpose="VERIFY_EMAIL"
                ).one()

                assert token.token_hash != otp

                assert verify_email_otp(user_id, otp)

                assert user.email_verified_at_utc is not None

        finally:
            db.session.rollback()

            user = User.query.filter_by(email=email).first()

            if user:
                db.session.delete(user)
                db.session.commit()

            db.session.remove()