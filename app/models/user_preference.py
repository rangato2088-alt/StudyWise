
from sqlalchemy.dialects.mysql import BIGINT, DATETIME
from sqlalchemy import FetchedValue

from app.extensions import db


class UserPreference(db.Model):

    __tablename__ = "user_preferences"

    user_id = db.Column(
        BIGINT(unsigned=True),
        db.ForeignKey(
            "users.user_id",
            ondelete="CASCADE"
        ),
        primary_key=True
    )

    timezone_name = db.Column(
        db.String(64),
        nullable=False
    )

    study_style = db.Column(
        db.Enum(
            "25_5",
            "35_10",
            "50_10",
            "UNSURE"
        ),
        nullable=False,
        server_default="UNSURE"
    )

    temporary_25_5_trial = db.Column(
        db.Boolean,
        nullable=False,
        server_default=db.text("0")
    )

    updated_at_utc = db.Column(
        DATETIME(fsp=3),
        nullable=False,
        server_default=db.text("CURRENT_TIMESTAMP(3)"),
        server_onupdate=FetchedValue()
    )
