
from sqlalchemy.dialects.mysql import (
    BIGINT,
    TINYINT,
    INTEGER,
    DATETIME
)

from app.extensions import db


class ExecutableTask(db.Model):

    __tablename__ = "executable_tasks"

    task_id = db.Column(
        BIGINT(unsigned=True),
        primary_key=True,
        autoincrement=True
    )

    main_task_id = db.Column(
        BIGINT(unsigned=True),
        db.ForeignKey(
            "main_tasks.main_task_id"
        ),
        nullable=False
    )

    unit_kind = db.Column(
        db.Enum(
            "STANDALONE",
            "SUBTASK"
        ),
        nullable=False
    )

    subtask_title = db.Column(
        db.String(240),
        nullable=True
    )

    task_type_id = db.Column(
        TINYINT(unsigned=True),
        db.ForeignKey(
            "academic_task_types.task_type_id"
        ),
        nullable=True
    )

    other_task_type_name = db.Column(
        db.String(120),
        nullable=True
    )

    remaining_focus_minutes = db.Column(
        INTEGER(unsigned=True),
        nullable=False
    )

    difficulty = db.Column(
        TINYINT(unsigned=True),
        nullable=False
    )

    splitting_allowed = db.Column(
        db.Boolean,
        nullable=False,
        server_default=db.text("1")
    )

    progress_state = db.Column(
        db.Enum(
            "NOT_STARTED",
            "IN_PROGRESS",
            "COMPLETED"
        ),
        nullable=False,
        server_default="NOT_STARTED"
    )

    completed_at_utc = db.Column(
        DATETIME(fsp=3),
        nullable=True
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

    def __repr__(self):

        return (
            f"<ExecutableTask {self.task_id}: "
            f"{self.unit_kind}>"
        )
