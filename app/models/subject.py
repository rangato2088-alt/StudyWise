
from sqlalchemy.dialects.mysql import BIGINT

from app.extensions import db


class Subject(db.Model):

    __tablename__ = "subjects"

    __table_args__ = (
        db.UniqueConstraint(
            "user_id",
            "subject_name",
            name="uq_subject_user_name"
        ),
    )

    subject_id = db.Column(
        BIGINT(unsigned=True),
        primary_key=True,
        autoincrement=True
    )

    user_id = db.Column(
        BIGINT(unsigned=True),
        db.ForeignKey("users.user_id"),
        nullable=False
    )

    subject_name = db.Column(
        db.String(120),
        nullable=False
    )

    def __repr__(self):

        return (
            f"<Subject {self.subject_id}: "
            f"{self.subject_name}>"
        )
