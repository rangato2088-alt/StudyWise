
from datetime import date, datetime, timezone
from uuid import uuid4

import pytest

from app import create_app
from app.extensions import db

from app.models.user import User
from app.models.planning_period import PlanningPeriod

from app.services.registration_service import register_user

from app.services.planning_period_service import (
    calculate_end_date,
    create_planning_period,
    update_planning_period,
    activate_planning_period,
    close_planning_period,
    get_active_planning_period
)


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
                "Lifecycle Test Student",
                f"lifecycle_{uuid4().hex}@example.com",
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

            PlanningPeriod.query.filter_by(
                user_id=user_id
            ).delete(synchronize_session=False)

            student = db.session.get(User, user_id)

            if student is not None:

                db.session.delete(student)

        db.session.commit()


def create_draft(user_id):

    return create_planning_period(
        user_id=user_id,
        start_date=date(2026, 12, 1),
        length_kind="7_DAYS",
        allocation_percent=80
    )


# ========================================
# UPDATE PLANNING PERIOD TESTS
# ========================================

def test_update_draft_period(students):

    period = create_draft(students[0])

    updated = update_planning_period(
        students[0],
        period.period_id,
        date(2026, 12, 5),
        "14_DAYS",
        90
    )

    assert updated.start_date == date(2026, 12, 5)
    assert updated.end_date == date(2026, 12, 18)
    assert updated.length_kind == "14_DAYS"
    assert updated.allocation_percent == 90
    assert updated.period_status == "DRAFT"
    assert updated.input_revision == 2


def test_unchanged_period_revision(students):

    period = create_draft(students[0])

    updated = update_planning_period(
        students[0],
        period.period_id,
        date(2026, 12, 1),
        "7_DAYS",
        80
    )

    assert updated.input_revision == 1


def test_invalid_update_allocation(students):

    period = create_draft(students[0])

    with pytest.raises(ValueError):

        update_planning_period(
            students[0],
            period.period_id,
            date(2026, 12, 1),
            "7_DAYS",
            75
        )

    assert period.allocation_percent == 80
    assert period.input_revision == 1


def test_cannot_update_another_students_period(students):

    period = create_draft(students[0])

    with pytest.raises(ValueError):

        update_planning_period(
            students[1],
            period.period_id,
            date(2026, 12, 5),
            "14_DAYS",
            90
        )


def test_cannot_update_active_period(students):

    period = create_draft(students[0])

    activate_planning_period(
        students[0],
        period.period_id
    )

    with pytest.raises(ValueError):

        update_planning_period(
            students[0],
            period.period_id,
            date(2026, 12, 5),
            "14_DAYS",
            90
        )


def test_cannot_update_closed_period(students):

    period = create_draft(students[0])

    activate_planning_period(
        students[0],
        period.period_id
    )

    close_planning_period(
        students[0],
        period.period_id
    )

    with pytest.raises(ValueError):

        update_planning_period(
            students[0],
            period.period_id,
            date(2026, 12, 5),
            "14_DAYS",
            90
        )


# ========================================
# ACTIVATION TESTS
# ========================================

def test_activate_draft_period(students):

    period = create_draft(students[0])

    activated = activate_planning_period(
        students[0],
        period.period_id
    )

    assert activated.period_status == "ACTIVE"
    assert activated.active_user_key == students[0]
    assert activated.input_revision == 2


def test_retrieve_active_period(students):

    period = create_draft(students[0])

    activate_planning_period(
        students[0],
        period.period_id
    )

    active = get_active_planning_period(
        students[0]
    )

    assert active.period_id == period.period_id


def test_only_one_active_period(students):

    first = create_draft(students[0])
    second = create_draft(students[0])

    activate_planning_period(
        students[0],
        first.period_id
    )

    with pytest.raises(ValueError):

        activate_planning_period(
            students[0],
            second.period_id
        )

    assert first.period_status == "ACTIVE"
    assert second.period_status == "DRAFT"


def test_different_students_can_activate(students):

    first = create_draft(students[0])
    second = create_draft(students[1])

    activate_planning_period(
        students[0],
        first.period_id
    )

    activate_planning_period(
        students[1],
        second.period_id
    )

    assert first.period_status == "ACTIVE"
    assert second.period_status == "ACTIVE"


def test_cannot_activate_another_students_period(students):

    period = create_draft(students[0])

    with pytest.raises(ValueError):

        activate_planning_period(
            students[1],
            period.period_id
        )


def test_cannot_activate_twice(students):

    period = create_draft(students[0])

    activate_planning_period(
        students[0],
        period.period_id
    )

    with pytest.raises(ValueError):

        activate_planning_period(
            students[0],
            period.period_id
        )

    assert period.input_revision == 2


# ========================================
# CLOSING TESTS
# ========================================

def test_close_active_period(students):

    period = create_draft(students[0])

    activate_planning_period(
        students[0],
        period.period_id
    )

    closed = close_planning_period(
        students[0],
        period.period_id
    )

    assert closed.period_status == "CLOSED"
    assert closed.active_user_key is None
    assert closed.input_revision == 3

    assert get_active_planning_period(
        students[0]
    ) is None


def test_cannot_close_draft_period(students):

    period = create_draft(students[0])

    with pytest.raises(ValueError):

        close_planning_period(
            students[0],
            period.period_id
        )


def test_cannot_close_another_students_period(students):

    period = create_draft(students[0])

    activate_planning_period(
        students[0],
        period.period_id
    )

    with pytest.raises(ValueError):

        close_planning_period(
            students[1],
            period.period_id
        )

    assert period.period_status == "ACTIVE"


def test_cannot_reactivate_closed_period(students):

    period = create_draft(students[0])

    activate_planning_period(
        students[0],
        period.period_id
    )

    close_planning_period(
        students[0],
        period.period_id
    )

    with pytest.raises(ValueError):

        activate_planning_period(
            students[0],
            period.period_id
        )


def test_activate_new_period_after_closing(students):

    first = create_draft(students[0])
    second = create_draft(students[0])

    activate_planning_period(
        students[0],
        first.period_id
    )

    close_planning_period(
        students[0],
        first.period_id
    )

    activate_planning_period(
        students[0],
        second.period_id
    )

    assert first.period_status == "CLOSED"
    assert second.period_status == "ACTIVE"


# ========================================
# ADDITIONAL SECURITY TESTS
# ========================================

def test_suspended_student_cannot_activate(students):

    period = create_draft(students[0])

    student = db.session.get(User, students[0])

    student.account_status = "SUSPENDED"

    db.session.commit()

    with pytest.raises(ValueError):

        activate_planning_period(
            students[0],
            period.period_id
        )


def test_unverified_student_cannot_activate(students):

    period = create_draft(students[0])

    student = db.session.get(User, students[0])

    student.email_verified_at_utc = None

    db.session.commit()

    with pytest.raises(ValueError):

        activate_planning_period(
            students[0],
            period.period_id
        )


# ========================================
# CALENDAR MONTH EDGE CASES
# ========================================

@pytest.mark.parametrize(
    "start, expected",
    [
        (date(2026, 1, 31), date(2026, 2, 28)),
        (date(2028, 1, 31), date(2028, 2, 29)),
        (date(2026, 12, 15), date(2027, 1, 14))
    ]
)
def test_calendar_month_edge_cases(start, expected):

    assert calculate_end_date(
        start,
        "CALENDAR_MONTH"
    ) == expected
