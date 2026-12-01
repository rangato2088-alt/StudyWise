
from sqlalchemy.dialects.mysql import BIGINT, DATETIME

from app.extensions import db


class PersonalizationConsent(db.Model):

    __tablename__ = "personalization_consents"

    consent_id = db.Column(
        BIGINT(unsigned=True),
        primary_key=True,
        autoincrement=True
    )

    user_id = db.Column(
        BIGINT(unsigned=True),
        db.ForeignKey("users.user_id"),
        nullable=False
    )

    consent_granted = db.Column(
        db.Boolean,
        nullable=False
    )

    explanation_version = db.Column(
        db.String(30),
        nullable=False
    )

    decided_at_utc = db.Column(
        DATETIME(fsp=3),
        nullable=False,
        server_default=db.text("CURRENT_TIMESTAMP(3)")
    )

    __table_args__ = (
        db.CheckConstraint(
            "consent_granted IN (0, 1)"
        ),
        db.Index(
            "ix_consent_user_history",
            "user_id",
            "decided_at_utc",
            "consent_id"
        ),
    )
