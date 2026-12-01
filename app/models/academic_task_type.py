
from sqlalchemy.dialects.mysql import TINYINT

from app.extensions import db


class AcademicTaskType(db.Model):

    __tablename__ = "academic_task_types"

    task_type_id = db.Column(
        TINYINT(unsigned=True),
        primary_key=True,
        autoincrement=False
    )

    task_type_code = db.Column(
        db.String(40),
        nullable=False,
        unique=True
    )

    task_type_name = db.Column(
        db.String(120),
        nullable=False,
        unique=True
    )

    sort_order = db.Column(
        TINYINT(unsigned=True),
        nullable=False,
        unique=True
    )

    is_enabled = db.Column(
        db.Boolean,
        nullable=False,
        server_default=db.text("1")
    )

    def __repr__(self):

        return f"<AcademicTaskType {self.task_type_name}>"
