
from sqlalchemy.dialects.mysql import (
    BIGINT,
    TINYINT,
    DATETIME
)

from app.extensions import db


class MainTask(db.Model):

    __tablename__ = "main_tasks"

    main_task_id = db.Column(
        BIGINT(unsigned=True),
        primary_key=True,
        autoincrement=True
    )

    user_id = db.Column(
        BIGINT(unsigned=True),
        db.ForeignKey("users.user_id"),
        nullable=False
    )

    subject_id = db.Column(
        BIGINT(unsigned=True),
        db.ForeignKey("subjects.subject_id"),
        nullable=True
    )

    task_type_id = db.Column(
        TINYINT(unsigned=True),
        db.ForeignKey(
            "academic_task_types.task_type_id"
        ),
        nullable=False
    )

    other_task_type_name = db.Column(
        db.String(120),
        nullable=True
    )

    title = db.Column(
        db.String(240),
        nullable=False
    )

    notes = db.Column(
        db.Text,
        nullable=True
    )

    task_kind = db.Column(
        db.Enum(
            "STANDALONE",
            "GROUP"
        ),
        nullable=False
    )

    deadline_at_utc = db.Column(
        DATETIME(fsp=3),
        nullable=True
    )

    importance = db.Column(
        TINYINT(unsigned=True),
        nullable=False
    )

    created_at_utc = db.Column(
        DATETIME(fsp=3),
        nullable=False,
        server_default=db.text(
            "CURRENT_TIMESTAMP(3)"
        )
    )

    updated_at_utc = db.Column(
        DATETIME(fsp=3),
        nullable=False,
        server_default=db.text(
            "CURRENT_TIMESTAMP(3)"
        ),
        server_onupdate=db.FetchedValue()
    )

    deleted_at_utc = db.Column(
        DATETIME(fsp=3),
        nullable=True
    )

    def __repr__(self):

        return (
            f"<MainTask {self.main_task_id}: "
            f"{self.title}>"
        )
