
from sqlalchemy.dialects.mysql import BIGINT, DATETIME

from app.extensions import db


class AvailabilityOccurrence(db.Model):

    __tablename__ = "availability_occurrences"

    occurrence_id = db.Column(
        BIGINT(unsigned=True),
        primary_key=True,
        autoincrement=True
    )

    availability_rule_id = db.Column(
        BIGINT(unsigned=True),
        db.ForeignKey(
            "availability_rules.availability_rule_id",
            ondelete="CASCADE"
        ),
        nullable=False
    )

    local_date = db.Column(
        db.Date,
        nullable=False
    )

    start_at_utc = db.Column(
        DATETIME(fsp=3),
        nullable=False
    )

    end_at_utc = db.Column(
        DATETIME(fsp=3),
        nullable=False
    )

    __table_args__ = (
        db.CheckConstraint(
            "end_at_utc > start_at_utc"
        ),
        db.UniqueConstraint(
            "availability_rule_id",
            "start_at_utc",
            "end_at_utc",
            name="uq_rule_occurrence"
        ),
        db.Index(
            "ix_occurrence_window",
            "start_at_utc",
            "end_at_utc"
        ),
    )
