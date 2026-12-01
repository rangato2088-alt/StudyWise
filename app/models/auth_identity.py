from app.extensions import db
from sqlalchemy.dialects.mysql import BIGINT, DATETIME, ENUM


class AuthIdentity(db.Model):
    __tablename__ = "auth_identities"

    identity_id = db.Column(
        BIGINT(unsigned=True),
        primary_key=True,
        autoincrement=True
    )

    user_id = db.Column(
        BIGINT(unsigned=True),
        db.ForeignKey("users.user_id", ondelete="CASCADE"),
        nullable=False
    )

    provider_code = db.Column(
        ENUM("PASSWORD", "GOOGLE", "MICROSOFT", "OTHER"),
        nullable=False
    )

    provider_subject = db.Column(
        db.String(255), nullable=True
    )

    password_hash = db.Column(
        db.String(255), nullable=True
    )

    created_at_utc = db.Column(
        DATETIME(fsp=3),
        nullable=False,
        server_default=db.text("CURRENT_TIMESTAMP(3)")
    )

    __table_args__ = (
        db.UniqueConstraint(
            "user_id", "provider_code",
            name="uq_user_provider"
        ),
        db.UniqueConstraint(
            "provider_code", "provider_subject",
            name="uq_external_identity"
        ),
        db.CheckConstraint(
            "(provider_code = 'PASSWORD' "
            "AND password_hash IS NOT NULL "
            "AND provider_subject IS NULL) OR "
            "(provider_code <> 'PASSWORD' "
            "AND provider_subject IS NOT NULL "
            "AND password_hash IS NULL)"
        ),
    )