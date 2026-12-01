
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models.subject import Subject

from app.services.planning_period_service import (
    lock_student
)


MAX_SUBJECT_NAME_LENGTH = 120


# ========================================
# VALIDATE SUBJECT NAME
# ========================================

def validate_subject_name(subject_name):

    if not isinstance(subject_name, str):

        raise ValueError(
            "Subject name must be text."
        )

    cleaned_name = " ".join(
        subject_name.split()
    )

    if not cleaned_name:

        raise ValueError(
            "Subject name is required."
        )

    if len(cleaned_name) > MAX_SUBJECT_NAME_LENGTH:

        raise ValueError(
            "Subject name cannot exceed "
            "120 characters."
        )

    return cleaned_name


# ========================================
# CHECK DUPLICATE SUBJECT
# ========================================

def subject_name_exists(
    user_id,
    subject_name,
    exclude_subject_id=None
):

    query = Subject.query.filter(
        Subject.user_id == user_id,
        Subject.subject_name == subject_name
    )

    if exclude_subject_id is not None:

        query = query.filter(
            Subject.subject_id != exclude_subject_id
        )

    return query.first() is not None


# ========================================
# CREATE SUBJECT
# ========================================

def create_subject(user_id, subject_name):

    try:

        lock_student(user_id)

        cleaned_name = validate_subject_name(
            subject_name
        )

        if subject_name_exists(
            user_id,
            cleaned_name
        ):

            raise ValueError(
                "A subject with this name "
                "already exists."
            )

        subject = Subject(
            user_id=user_id,
            subject_name=cleaned_name
        )

        db.session.add(subject)

        db.session.commit()

        return subject

    except IntegrityError as error:

        db.session.rollback()

        raise ValueError(
            "Unable to create subject. "
            "The subject name may already exist."
        ) from error

    except Exception:

        db.session.rollback()

        raise


# ========================================
# GET ALL STUDENT SUBJECTS
# ========================================

def get_subjects(user_id):

    return Subject.query.filter_by(
        user_id=user_id
    ).order_by(
        Subject.subject_name.asc(),
        Subject.subject_id.asc()
    ).all()


# ========================================
# GET ONE OWNED SUBJECT
# ========================================

def get_subject(user_id, subject_id):

    return Subject.query.filter_by(
        user_id=user_id,
        subject_id=subject_id
    ).first()


# ========================================
# LOCK OWNED SUBJECT
# ========================================

def lock_owned_subject(user_id, subject_id):

    subject = db.session.execute(

        select(Subject)

        .where(
            Subject.user_id == user_id,
            Subject.subject_id == subject_id
        )

        .with_for_update()

        .execution_options(
            populate_existing=True
        )

    ).scalar_one_or_none()

    if subject is None:

        raise ValueError(
            "Subject not found."
        )

    return subject


# ========================================
# UPDATE SUBJECT
# ========================================

def update_subject(
    user_id,
    subject_id,
    subject_name
):

    try:

        lock_student(user_id)

        subject = lock_owned_subject(
            user_id,
            subject_id
        )

        cleaned_name = validate_subject_name(
            subject_name
        )

        if subject_name_exists(
            user_id,
            cleaned_name,
            exclude_subject_id=subject_id
        ):

            raise ValueError(
                "A subject with this name "
                "already exists."
            )

        subject.subject_name = cleaned_name

        db.session.commit()

        return subject

    except IntegrityError as error:

        db.session.rollback()

        raise ValueError(
            "Unable to update subject. "
            "The subject name may already exist."
        ) from error

    except Exception:

        db.session.rollback()

        raise


# ========================================
# CHECK SUBJECT TASK USAGE
# ========================================

def subject_has_tasks(subject_id):

    result = db.session.execute(

        text(
            """
            SELECT 1
            FROM main_tasks
            WHERE subject_id = :subject_id
            LIMIT 1
            """
        ),

        {
            "subject_id": subject_id
        }

    ).scalar()

    return result is not None


# ========================================
# SAFELY DELETE SUBJECT
# ========================================

def delete_subject(user_id, subject_id):

    try:

        lock_student(user_id)

        subject = lock_owned_subject(
            user_id,
            subject_id
        )

        if subject_has_tasks(subject.subject_id):

            raise ValueError(
                "This subject cannot be deleted "
                "because academic tasks are "
                "associated with it."
            )

        db.session.delete(subject)

        db.session.commit()

    except IntegrityError as error:

        db.session.rollback()

        raise ValueError(
            "This subject cannot be deleted "
            "because related records exist."
        ) from error

    except Exception:

        db.session.rollback()

        raise
