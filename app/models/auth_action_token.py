from app.extensions import db
from sqlalchemy.dialects.mysql import BIGINT, DATETIME, ENUM, TINYINT


class AuthActionToken(db.Model):
    __tablename__ = "auth_action_tokens"

    token_id = db.Column(
        BIGINT(unsigned=True),
        primary_key=True,
        autoincrement=True
    )

    user_id = db.Column(
        BIGINT(unsigned=True),
        db.ForeignKey("users.user_id", ondelete="CASCADE"),
        nullable=False
    )

    token_hash = db.Column(
        db.CHAR(64),
        nullable=False,
        unique=True
    )

    purpose = db.Column(
        ENUM("VERIFY_EMAIL", "RESET_PASSWORD"),
        nullable=False
    )

    expires_at_utc = db.Column(
        DATETIME(fsp=3),
        nullable=False
    )

    consumed_at_utc = db.Column(
        DATETIME(fsp=3),
        nullable=True
    )

    created_at_utc = db.Column(
        DATETIME(fsp=3),
        nullable=False,
        server_default=db.text("CURRENT_TIMESTAMP(3)")
    )

    failed_attempts = db.Column(
        TINYINT(unsigned=True),
        nullable=False,
        server_default="0"
    )

    __table_args__ = (
        db.CheckConstraint(
            "failed_attempts <= 5",
            name="chk_token_attempts"
        ),
    )