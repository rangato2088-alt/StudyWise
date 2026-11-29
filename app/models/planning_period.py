
from sqlalchemy.dialects.mysql import BIGINT, TINYINT, DATETIME

from app.extensions import db


class PlanningPeriod(db.Model):

    __tablename__ = "planning_periods"

    period_id = db.Column(
        BIGINT(unsigned=True),
        primary_key=True,
        autoincrement=True
    )

    user_id = db.Column(
        BIGINT(unsigned=True),
        db.ForeignKey("users.user_id"),
        nullable=False
    )

    start_date = db.Column(
        db.Date,
        nullable=False
    )

    end_date = db.Column(
        db.Date,
        nullable=False
    )

    length_kind = db.Column(
        db.Enum(
            "7_DAYS",
            "14_DAYS",
            "CALENDAR_MONTH",
            "CUSTOM"
        ),
        nullable=False
    )

    allocation_percent = db.Column(
        TINYINT(unsigned=True),
        nullable=False
    )

    period_status = db.Column(
        db.Enum("DRAFT", "ACTIVE", "CLOSED"),
        nullable=False,
        server_default="DRAFT"
    )

    input_revision = db.Column(
        BIGINT(unsigned=True),
        nullable=False,
        server_default=db.text("1")
    )

    active_user_key = db.Column(
        BIGINT(unsigned=True),
        db.Computed(
            "IF(period_status='ACTIVE', user_id, NULL)",
            persisted=True
        ),
        nullable=True,
        unique=True
    )

    created_at_utc = db.Column(
        DATETIME(fsp=3),
        nullable=False,
        server_default=db.text("CURRENT_TIMESTAMP(3)")
    )

    __table_args__ = (
        db.CheckConstraint(
            "start_date <= end_date"
        ),
        db.CheckConstraint(
            "allocation_percent IN (70, 80, 90, 100)"
        ),
        db.Index(
            "ix_period_user_status",
            "user_id",
            "period_status",
            "start_date"
        ),
    )
