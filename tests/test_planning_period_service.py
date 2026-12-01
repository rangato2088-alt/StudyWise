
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
    get_planning_periods,
    get_planning_period,
    get_active_planning_period,
    get_period_days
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
                "Planning Test Student",
                f"planning_{uuid4().hex}@example.com",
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


# ========================================
# DATE CALCULATION TESTS
# ========================================

@pytest.mark.parametrize(
    "kind, expected",
    [
        ("7_DAYS", date(2026, 12, 7)),
        ("14_DAYS", date(2026, 12, 14)),
        ("CALENDAR_MONTH", date(2026, 12, 31))
    ]
)
def test_standard_period_lengths(kind, expected):

    result = calculate_end_date(
        date(2026, 12, 1),
        kind
    )

    assert result == expected


def test_leap_year():

    result = calculate_end_date(
        date(2028, 2, 1),
        "CALENDAR_MONTH"
    )

    assert result == date(2028, 2, 29)


def test_year_transition():

    result = calculate_end_date(
        date(2026, 12, 29),
        "7_DAYS"
    )

    assert result == date(2027, 1, 4)


def test_custom_period():

    result = calculate_end_date(
        date(2026, 12, 1),
        "CUSTOM",
        date(2026, 12, 20)
    )

    assert result == date(2026, 12, 20)


def test_single_day_custom_period():

    result = calculate_end_date(
        date(2026, 12, 1),
        "CUSTOM",
        date(2026, 12, 1)
    )

    assert result == date(2026, 12, 1)


def test_invalid_custom_end_date():

    with pytest.raises(ValueError):

        calculate_end_date(
            date(2026, 12, 10),
            "CUSTOM",
            date(2026, 12, 1)
        )


def test_missing_custom_end_date():

    with pytest.raises(ValueError):

        calculate_end_date(
            date(2026, 12, 1),
            "CUSTOM"
        )


def test_invalid_period_type():

    with pytest.raises(ValueError):

        calculate_end_date(
            date(2026, 12, 1),
            "INVALID"
        )


def test_invalid_start_date():

    with pytest.raises(ValueError):

        calculate_end_date(
            "2026-12-01",
            "7_DAYS"
        )


# ========================================
# DATABASE INTEGRATION TESTS
# ========================================

@pytest.mark.parametrize(
    "allocation",
    [70, 80, 90, 100]
)
def test_create_planning_period(students, allocation):

    user_id = students[0]

    period = create_planning_period(
        user_id=user_id,
        start_date=date(2026, 12, 1),
        length_kind="7_DAYS",
        allocation_percent=allocation
    )

    period_id = period.period_id

    db.session.expire_all()

    saved_period = db.session.get(
        PlanningPeriod,
        period_id
    )

    assert saved_period.user_id == user_id

    assert saved_period.start_date == date(
        2026, 12, 1
    )

    assert saved_period.end_date == date(
        2026, 12, 7
    )

    assert saved_period.allocation_percent == allocation

    assert saved_period.period_status == "DRAFT"

    assert saved_period.input_revision == 1

    assert saved_period.active_user_key is None


@pytest.mark.parametrize(
    "allocation",
    [0, 75, 110, "80", True]
)
def test_invalid_allocation(students, allocation):

    with pytest.raises(ValueError):

        create_planning_period(
            user_id=students[0],
            start_date=date(2026, 12, 1),
            length_kind="7_DAYS",
            allocation_percent=allocation
        )


def test_student_period_ownership(students):

    first_student, second_student = students

    period = create_planning_period(
        first_student,
        date(2026, 12, 1),
        "7_DAYS",
        80
    )

    assert get_planning_period(
        first_student,
        period.period_id
    ) is not None

    assert get_planning_period(
        second_student,
        period.period_id
    ) is None


def test_list_student_periods(students):

    first_student, second_student = students

    older = create_planning_period(
        first_student,
        date(2026, 12, 1),
        "7_DAYS",
        80
    )

    newer = create_planning_period(
        first_student,
        date(2026, 12, 15),
        "7_DAYS",
        90
    )

    create_planning_period(
        second_student,
        date(2026, 12, 20),
        "7_DAYS",
        70
    )

    periods = get_planning_periods(first_student)

    assert len(periods) == 2

    assert periods[0].period_id == newer.period_id

    assert periods[1].period_id == older.period_id


def test_no_active_planning_period(students):

    create_planning_period(
        students[0],
        date(2026, 12, 1),
        "7_DAYS",
        80
    )

    assert get_active_planning_period(
        students[0]
    ) is None


def test_period_day_count(students):

    period = create_planning_period(
        students[0],
        date(2026, 12, 1),
        "14_DAYS",
        80
    )

    assert get_period_days(period) == 14


def test_suspended_student(students):

    student = db.session.get(User, students[0])

    student.account_status = "SUSPENDED"

    db.session.commit()

    with pytest.raises(ValueError):

        create_planning_period(
            students[0],
            date(2026, 12, 1),
            "7_DAYS",
            80
        )


def test_unverified_student(students):

    student = db.session.get(User, students[0])

    student.email_verified_at_utc = None

    db.session.commit()

    with pytest.raises(ValueError):

        create_planning_period(
            students[0],
            date(2026, 12, 1),
            "7_DAYS",
            80
        )
