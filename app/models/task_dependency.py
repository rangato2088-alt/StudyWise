
from sqlalchemy.dialects.mysql import BIGINT

from app.extensions import db


class TaskDependency(db.Model):

    __tablename__ = "task_dependencies"

    __table_args__ = (
        db.CheckConstraint(
            "predecessor_task_id <> successor_task_id"
        ),
    )

    predecessor_task_id = db.Column(
        BIGINT(unsigned=True),
        db.ForeignKey("executable_tasks.task_id"),
        primary_key=True
    )

    successor_task_id = db.Column(
        BIGINT(unsigned=True),
        db.ForeignKey("executable_tasks.task_id"),
        primary_key=True
    )

    def __repr__(self):

        return (
            f"<TaskDependency "
            f"{self.predecessor_task_id} -> "
            f"{self.successor_task_id}>"
        )
