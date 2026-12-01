
from datetime import datetime, timezone
from uuid import uuid4

import pytest

from sqlalchemy import text

from app import create_app
from app.extensions import db

from app.models.user import User
from app.models.subject import Subject

from app.services.registration_service import register_user

from app.services.subject_service import (
    validate_subject_name,
    create_subject,
    get_subjects,
    get_subject,
    update_subject,
    delete_subject,
    subject_has_tasks,
    subject_name_exists
)


# ========================================
# TEST ENVIRONMENT
# ========================================

@pytest.fixture
def app():

    application = create_app()

    application.config["TESTING"] = True

    with application.app_context():

        yield application

        db.session.remove()


@pytest.fixture
def students(app):

    student_ids = []

    try:

        for _ in range(2):

            student = register_user(
                "Subject Test Student",
                f"subject_{uuid4().hex}@example.com",
                "StudyWise@Test2026!"
            )

            student_ids.append(student.user_id)

            student.email_verified_at_utc = (
                datetime.now(timezone.utc)
                .replace(tzinfo=None)
            )

            db.session.commit()

        yield student_ids

    finally:

        db.session.rollback()

        for user_id in student_ids:

            db.session.execute(
                text(
                    """
                    DELETE FROM main_tasks
                    WHERE user_id = :user_id
                    """
                ),
                {"user_id": user_id}
            )

            Subject.query.filter_by(
                user_id=user_id
            ).delete(synchronize_session=False)

            db.session.flush()

            student = db.session.get(
                User,
                user_id
            )

            if student is not None:

                db.session.delete(student)

        db.session.commit()


@pytest.fixture
def subject(students):

    return create_subject(
        students[0],
        "Data Structures"
    )


# ========================================
# SUBJECT NAME VALIDATION
# ========================================

def test_valid_subject_name():

    assert validate_subject_name(
        "Data Structures"
    ) == "Data Structures"


def test_remove_outer_whitespace():

    assert validate_subject_name(
        "  Data Structures  "
    ) == "Data Structures"


def test_remove_repeated_whitespace():

    assert validate_subject_name(
        "Data    Structures"
    ) == "Data Structures"


def test_maximum_subject_name_length():

    name = "A" * 120

    assert validate_subject_name(name) == name


@pytest.mark.parametrize(
    "invalid_name",
    [
        None,
        123,
        "",
        "   ",
        "A" * 121
    ]
)
def test_invalid_subject_names(invalid_name):

    with pytest.raises(ValueError):

        validate_subject_name(invalid_name)


# ========================================
# CREATE SUBJECT
# ========================================

def test_create_subject(students):

    result = create_subject(
        students[0],
        "Programming"
    )

    assert result.subject_id is not None

    assert result.subject_name == "Programming"

    assert result.user_id == students[0]


def test_create_subject_cleans_name(students):

    result = create_subject(
        students[0],
        "  Database    Systems  "
    )

    assert result.subject_name == (
        "Database Systems"
    )


def test_create_subject_persists(students):

    result = create_subject(
        students[0],
        "Software Engineering"
    )

    subject_id = result.subject_id

    db.session.expire_all()

    saved = db.session.get(
        Subject,
        subject_id
    )

    assert saved.subject_name == (
        "Software Engineering"
    )


# ========================================
# DUPLICATE SUBJECT PROTECTION
# ========================================

def test_duplicate_subject_rejected(
    students,
    subject
):

    with pytest.raises(ValueError):

        create_subject(
            students[0],
            "Data Structures"
        )

    assert len(
        get_subjects(students[0])
    ) == 1


def test_duplicate_whitespace_rejected(
    students,
    subject
):

    with pytest.raises(ValueError):

        create_subject(
            students[0],
            "  Data    Structures  "
        )


def test_same_name_different_students(
    students,
    subject
):

    another = create_subject(
        students[1],
        "Data Structures"
    )

    assert another.subject_id != (
        subject.subject_id
    )

    assert another.user_id == students[1]


def test_subject_name_exists(
    students,
    subject
):

    assert subject_name_exists(
        students[0],
        "Data Structures"
    ) is True


def test_subject_name_not_found(students):

    assert subject_name_exists(
        students[0],
        "Unknown Subject"
    ) is False


# ========================================
# RETRIEVE SUBJECTS
# ========================================

def test_empty_subject_list(students):

    assert get_subjects(students[0]) == []


def test_get_subjects_alphabetically(students):

    create_subject(
        students[0],
        "Programming"
    )

    create_subject(
        students[0],
        "Algorithms"
    )

    create_subject(
        students[0],
        "Database Systems"
    )

    names = [
        item.subject_name
        for item in get_subjects(students[0])
    ]

    assert names == [
        "Algorithms",
        "Database Systems",
        "Programming"
    ]


def test_get_owned_subject(
    students,
    subject
):

    result = get_subject(
        students[0],
        subject.subject_id
    )

    assert result is not None

    assert result.subject_id == (
        subject.subject_id
    )


def test_other_student_cannot_get_subject(
    students,
    subject
):

    result = get_subject(
        students[1],
        subject.subject_id
    )

    assert result is None


def test_subject_lists_are_isolated(
    students,
    subject
):

    create_subject(
        students[1],
        "Computer Networks"
    )

    first_list = get_subjects(students[0])

    second_list = get_subjects(students[1])

    assert len(first_list) == 1

    assert len(second_list) == 1

    assert first_list[0].subject_name == (
        "Data Structures"
    )

    assert second_list[0].subject_name == (
        "Computer Networks"
    )


# ========================================
# UPDATE SUBJECT
# ========================================

def test_update_subject(students, subject):

    updated = update_subject(
        students[0],
        subject.subject_id,
        "Algorithms"
    )

    assert updated.subject_name == "Algorithms"


def test_update_preserves_subject_id(
    students,
    subject
):

    original_id = subject.subject_id

    updated = update_subject(
        students[0],
        original_id,
        "Advanced Algorithms"
    )

    assert updated.subject_id == original_id


def test_update_cleans_name(
    students,
    subject
):

    updated = update_subject(
        students[0],
        subject.subject_id,
        "  Software    Engineering  "
    )

    assert updated.subject_name == (
        "Software Engineering"
    )


def test_update_same_name(
    students,
    subject
):

    updated = update_subject(
        students[0],
        subject.subject_id,
        "Data Structures"
    )

    assert updated.subject_name == (
        "Data Structures"
    )


def test_update_duplicate_name_rejected(
    students,
    subject
):

    create_subject(
        students[0],
        "Programming"
    )

    with pytest.raises(ValueError):

        update_subject(
            students[0],
            subject.subject_id,
            "Programming"
        )

    assert subject.subject_name == (
        "Data Structures"
    )


def test_update_invalid_name_rejected(
    students,
    subject
):

    with pytest.raises(ValueError):

        update_subject(
            students[0],
            subject.subject_id,
            ""
        )

    assert subject.subject_name == (
        "Data Structures"
    )


def test_other_student_cannot_update(
    students,
    subject
):

    with pytest.raises(ValueError):

        update_subject(
            students[1],
            subject.subject_id,
            "Unauthorised Change"
        )

    assert subject.subject_name == (
        "Data Structures"
    )


# ========================================
# DELETE SUBJECT
# ========================================

def test_delete_unused_subject(
    students,
    subject
):

    subject_id = subject.subject_id

    delete_subject(
        students[0],
        subject_id
    )

    assert get_subject(
        students[0],
        subject_id
    ) is None


def test_other_student_cannot_delete(
    students,
    subject
):

    with pytest.raises(ValueError):

        delete_subject(
            students[1],
            subject.subject_id
        )

    assert get_subject(
        students[0],
        subject.subject_id
    ) is not None


def test_deleted_subject_name_can_be_reused(
    students,
    subject
):

    delete_subject(
        students[0],
        subject.subject_id
    )

    created = create_subject(
        students[0],
        "Data Structures"
    )

    assert created.subject_name == (
        "Data Structures"
    )


# ========================================
# TASK ASSOCIATION PROTECTION
# ========================================

def test_unused_subject_has_no_tasks(
    students,
    subject
):

    assert subject_has_tasks(
        subject.subject_id
    ) is False


@pytest.mark.parametrize(
    "soft_deleted",
    [False, True]
)
def test_subject_with_tasks_cannot_be_deleted(
    students,
    subject,
    soft_deleted
):

    task_type_id = db.session.execute(
        text(
            """
            SELECT task_type_id
            FROM academic_task_types
            WHERE task_type_id <> 8
            ORDER BY task_type_id
            LIMIT 1
            """
        )
    ).scalar_one()

    deleted_at = None

    if soft_deleted:

        deleted_at = (
            datetime.now(timezone.utc)
            .replace(tzinfo=None)
        )

    db.session.execute(
        text(
            """
            INSERT INTO main_tasks (
                user_id,
                subject_id,
                task_type_id,
                title,
                task_kind,
                importance,
                deleted_at_utc
            )
            VALUES (
                :user_id,
                :subject_id,
                :task_type_id,
                :title,
                'STANDALONE',
                3,
                :deleted_at
            )
            """
        ),
        {
            "user_id": students[0],
            "subject_id": subject.subject_id,
            "task_type_id": task_type_id,
            "title": "Temporary Subject Test Task",
            "deleted_at": deleted_at
        }
    )

    db.session.commit()

    assert subject_has_tasks(
        subject.subject_id
    ) is True

    with pytest.raises(ValueError):

        delete_subject(
            students[0],
            subject.subject_id
        )

    assert get_subject(
        students[0],
        subject.subject_id
    ) is not None


# ========================================
# ACCOUNT SECURITY
# ========================================

def test_unverified_student_cannot_create_subject(
    students
):

    student = db.session.get(
        User,
        students[0]
    )

    student.email_verified_at_utc = None

    db.session.commit()

    with pytest.raises(ValueError):

        create_subject(
            students[0],
            "Programming"
        )


def test_suspended_student_cannot_create_subject(
    students
):

    student = db.session.get(
        User,
        students[0]
    )

    student.account_status = "SUSPENDED"

    db.session.commit()

    with pytest.raises(ValueError):

        create_subject(
            students[0],
            "Programming"
        )


# ========================================
# TRANSACTION ROLLBACK
# ========================================

def test_failed_update_rolls_back(
    students,
    subject,
    monkeypatch
):

    with monkeypatch.context() as patch:

        def simulated_failure():

            db.session.flush()

            raise RuntimeError(
                "Simulated database failure."
            )

        patch.setattr(
            db.session,
            "commit",
            simulated_failure
        )

        with pytest.raises(RuntimeError):

            update_subject(
                students[0],
                subject.subject_id,
                "Changed Subject"
            )

    saved = get_subject(
        students[0],
        subject.subject_id
    )

    assert saved.subject_name == (
        "Data Structures"
    )
