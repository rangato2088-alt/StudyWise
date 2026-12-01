
from sqlalchemy.dialects.mysql import BIGINT, INTEGER, DATETIME
from sqlalchemy import FetchedValue

from app.extensions import db


class User(db.Model):

    __tablename__ = "users"

    user_id = db.Column(
        BIGINT(unsigned=True),
        primary_key=True,
        autoincrement=True
    )

    public_id = db.Column(
        db.String(36),
        nullable=False,
        unique=True
    )

    display_name = db.Column(
        db.String(160),
        nullable=False
    )

    email = db.Column(
        db.String(254),
        nullable=False,
        unique=True
    )

    email_verified_at_utc = db.Column(
        DATETIME(fsp=3),
        nullable=True
    )

    account_status = db.Column(
        db.Enum("ACTIVE", "SUSPENDED", "CLOSED"),
        nullable=False,
        server_default="ACTIVE"
    )

    created_at_utc = db.Column(
        DATETIME(fsp=3),
        nullable=False,
        server_default=db.text("CURRENT_TIMESTAMP(3)")
    )

    updated_at_utc = db.Column(
        DATETIME(fsp=3),
        nullable=False,
        server_default=db.text("CURRENT_TIMESTAMP(3)"),
        server_onupdate=FetchedValue()
    )

    session_version = db.Column(
        INTEGER(unsigned=True),
        nullable=False,
        server_default=db.text("1")
    )
