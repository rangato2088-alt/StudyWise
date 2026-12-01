
import math

from datetime import datetime, timezone

from app.models.auth_action_token import AuthActionToken


RESEND_COOLDOWN_SECONDS = 60


def get_resend_remaining_seconds(user_id):

    latest_token = (
        AuthActionToken.query
        .filter_by(
            user_id=user_id,
            purpose="VERIFY_EMAIL"
        )
        .order_by(
            AuthActionToken.created_at_utc.desc(),
            AuthActionToken.token_id.desc()
        )
        .first()
    )

    if latest_token is None:
        return 0

    current_time = datetime.now(
        timezone.utc
    ).replace(tzinfo=None)

    elapsed_seconds = (
        current_time - latest_token.created_at_utc
    ).total_seconds()

    remaining_seconds = math.ceil(
        RESEND_COOLDOWN_SECONDS - elapsed_seconds
    )

    return min(
        RESEND_COOLDOWN_SECONDS,
        max(0, remaining_seconds)
    )
