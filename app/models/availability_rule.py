
from sqlalchemy.dialects.mysql import BIGINT, TINYINT

from app.extensions import db


class AvailabilityRule(db.Model):

    __tablename__ = "availability_rules"

    availability_rule_id = db.Column(
        BIGINT(unsigned=True),
        primary_key=True,
        autoincrement=True
    )

    period_id = db.Column(
        BIGINT(unsigned=True),
        db.ForeignKey(
            "planning_periods.period_id",
            ondelete="CASCADE"
        ),
        nullable=False
    )

    rule_kind = db.Column(
        db.Enum("ONE_DATE", "WEEKLY"),
        nullable=False
    )

    specific_local_date = db.Column(
        db.Date,
        nullable=True
    )

    iso_weekday = db.Column(
        TINYINT(unsigned=True),
        nullable=True
    )

    start_local_time = db.Column(
        db.Time,
        nullable=False
    )

    end_local_time = db.Column(
        db.Time,
        nullable=False
    )

    valid_from_date = db.Column(
        db.Date,
        nullable=True
    )

    valid_to_date = db.Column(
        db.Date,
        nullable=True
    )

    is_enabled = db.Column(
        db.Boolean,
        nullable=False,
        server_default=db.text("1")
    )

    __table_args__ = (
        db.CheckConstraint(
            "iso_weekday IS NULL OR "
            "iso_weekday BETWEEN 1 AND 7"
        ),
        db.CheckConstraint(
            "(rule_kind = 'ONE_DATE' "
            "AND specific_local_date IS NOT NULL "
            "AND iso_weekday IS NULL) "
            "OR "
            "(rule_kind = 'WEEKLY' "
            "AND specific_local_date IS NULL "
            "AND iso_weekday IS NOT NULL)"
        ),
        db.CheckConstraint(
            "valid_to_date IS NULL OR "
            "valid_from_date IS NULL OR "
            "valid_to_date >= valid_from_date"
        ),
    )
