
from datetime import date, datetime, time, timedelta, timezone
from uuid import uuid4

import pytest

from app import create_app
from app.extensions import db

from app.models.user import User
from app.models.planning_period import PlanningPeriod
from app.models.availability_rule import AvailabilityRule

from app.services.registration_service import register_user

from app.services.planning_period_service import (
    create_planning_period,
    activate_planning_period,
    get_student_today
)

from app.services.availability_service import (
    validate_time_range,
    create_availability_rule,
    get_availability_rules,
    set_availability_rule_enabled,
    delete_availability_rule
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
                "Availability Test Student",
                f"availability_{uuid4().hex}@example.com",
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

            periods = PlanningPeriod.query.filter_by(
                user_id=user_id
            ).all()

            for period in periods:

                AvailabilityRule.query.filter_by(
                    period_id=period.period_id
                ).delete(synchronize_session=False)

                db.session.delete(period)

            db.session.flush()

            student = db.session.get(User, user_id)

            if student is not None:

                db.session.delete(student)

        db.session.commit()


@pytest.fixture
def period(students):

    start_date = (
        get_student_today(students[0])
        + timedelta(days=7)
    )

    return create_planning_period(
        user_id=students[0],
        start_date=start_date,
        length_kind="14_DAYS",
        allocation_percent=80
    )


def create_weekly_rule(user_id, period_id):

    return create_availability_rule(
        user_id=user_id,
        period_id=period_id,
        rule_kind="WEEKLY",
        iso_weekday=1,
        start_local_time=time(8, 0),
        end_local_time=time(12, 0)
    )


# ========================================
# TIME VALIDATION TESTS
# ========================================

def test_valid_time_range():

    validate_time_range(
        time(8, 0),
        time(12, 0)
    )


@pytest.mark.parametrize(
    "start, end",
    [
        (time(12, 0), time(8, 0)),
        (time(8, 0), time(8, 0)),
        (time(22, 0), time(2, 0)),
        ("08:00", time(12, 0)),
        (time(8, 0), "12:00"),
        (time(8, 0, 30), time(12, 0)),
        (time(8, 0), time(12, 0, 30)),
        (
            time(8, 0, tzinfo=timezone.utc),
            time(12, 0)
        )
    ]
)
def test_invalid_time_ranges(start, end):

    with pytest.raises(ValueError):

        validate_time_range(start, end)


# ========================================
# CREATE AVAILABILITY RULES
# ========================================

def test_create_weekly_availability(
    students,
    period
):

    rule = create_weekly_rule(
        students[0],
        period.period_id
    )

    assert rule.rule_kind == "WEEKLY"
    assert rule.iso_weekday == 1
    assert rule.is_enabled is True
    assert rule.specific_local_date is None
    assert period.input_revision == 2


def test_create_specific_date_availability(
    students,
    period
):

    rule = create_availability_rule(
        user_id=students[0],
        period_id=period.period_id,
        rule_kind="ONE_DATE",
        specific_local_date=period.start_date,
        start_local_time=time(14, 0),
        end_local_time=time(17, 30)
    )

    assert rule.rule_kind == "ONE_DATE"
    assert rule.specific_local_date == period.start_date
    assert rule.iso_weekday is None
    assert rule.is_enabled is True


def test_rule_database_persistence(
    students,
    period
):

    rule = create_weekly_rule(
        students[0],
        period.period_id
    )

    rule_id = rule.availability_rule_id

    db.session.expire_all()

    saved = db.session.get(
        AvailabilityRule,
        rule_id
    )

    assert saved is not None
    assert saved.period_id == period.period_id
    assert saved.rule_kind == "WEEKLY"
    assert saved.start_local_time == time(8, 0)
    assert saved.end_local_time == time(12, 0)


@pytest.mark.parametrize(
    "weekday",
    [1, 2, 3, 4, 5, 6, 7]
)
def test_all_valid_weekdays(
    students,
    period,
    weekday
):

    rule = create_availability_rule(
        user_id=students[0],
        period_id=period.period_id,
        rule_kind="WEEKLY",
        iso_weekday=weekday,
        start_local_time=time(8, 0),
        end_local_time=time(10, 0)
    )

    assert rule.iso_weekday == weekday


@pytest.mark.parametrize(
    "weekday",
    [0, 8, -1, True, None]
)
def test_invalid_weekdays(
    students,
    period,
    weekday
):

    with pytest.raises(ValueError):

        create_availability_rule(
            user_id=students[0],
            period_id=period.period_id,
            rule_kind="WEEKLY",
            iso_weekday=weekday,
            start_local_time=time(8, 0),
            end_local_time=time(10, 0)
        )


# ========================================
# DATE VALIDATION
# ========================================

@pytest.mark.parametrize(
    "position",
    ["before", "after"]
)
def test_date_outside_period(
    students,
    period,
    position
):

    if position == "before":

        selected_date = (
            period.start_date - timedelta(days=1)
        )

    else:

        selected_date = (
            period.end_date + timedelta(days=1)
        )

    with pytest.raises(ValueError):

        create_availability_rule(
            user_id=students[0],
            period_id=period.period_id,
            rule_kind="ONE_DATE",
            specific_local_date=selected_date,
            start_local_time=time(8, 0),
            end_local_time=time(10, 0)
        )


def test_missing_specific_date(students, period):

    with pytest.raises(ValueError):

        create_availability_rule(
            user_id=students[0],
            period_id=period.period_id,
            rule_kind="ONE_DATE",
            start_local_time=time(8, 0),
            end_local_time=time(10, 0)
        )


def test_invalid_rule_kind(students, period):

    with pytest.raises(ValueError):

        create_availability_rule(
            user_id=students[0],
            period_id=period.period_id,
            rule_kind="INVALID",
            start_local_time=time(8, 0),
            end_local_time=time(10, 0)
        )


def test_weekly_rule_with_specific_date(
    students,
    period
):

    with pytest.raises(ValueError):

        create_availability_rule(
            user_id=students[0],
            period_id=period.period_id,
            rule_kind="WEEKLY",
            iso_weekday=1,
            specific_local_date=period.start_date,
            start_local_time=time(8, 0),
            end_local_time=time(10, 0)
        )


def test_weekly_rule_valid_date_range(
    students,
    period
):

    rule = create_availability_rule(
        user_id=students[0],
        period_id=period.period_id,
        rule_kind="WEEKLY",
        iso_weekday=1,
        valid_from_date=period.start_date,
        valid_to_date=period.end_date,
        start_local_time=time(8, 0),
        end_local_time=time(10, 0)
    )

    assert rule.valid_from_date == period.start_date
    assert rule.valid_to_date == period.end_date


def test_reversed_weekly_date_range(
    students,
    period
):

    with pytest.raises(ValueError):

        create_availability_rule(
            user_id=students[0],
            period_id=period.period_id,
            rule_kind="WEEKLY",
            iso_weekday=1,
            valid_from_date=period.end_date,
            valid_to_date=period.start_date,
            start_local_time=time(8, 0),
            end_local_time=time(10, 0)
        )


# ========================================
# ENABLE, DISABLE AND DELETE RULES
# ========================================

def test_disable_availability(students, period):

    rule = create_weekly_rule(
        students[0],
        period.period_id
    )

    updated = set_availability_rule_enabled(
        students[0],
        period.period_id,
        rule.availability_rule_id,
        False
    )

    assert updated.is_enabled is False
    assert period.input_revision == 3


def test_enable_availability(students, period):

    rule = create_weekly_rule(
        students[0],
        period.period_id
    )

    set_availability_rule_enabled(
        students[0],
        period.period_id,
        rule.availability_rule_id,
        False
    )

    updated = set_availability_rule_enabled(
        students[0],
        period.period_id,
        rule.availability_rule_id,
        True
    )

    assert updated.is_enabled is True
    assert period.input_revision == 4


def test_unchanged_status_revision(
    students,
    period
):

    rule = create_weekly_rule(
        students[0],
        period.period_id
    )

    set_availability_rule_enabled(
        students[0],
        period.period_id,
        rule.availability_rule_id,
        True
    )

    assert period.input_revision == 2


def test_invalid_enabled_status(students, period):

    rule = create_weekly_rule(
        students[0],
        period.period_id
    )

    with pytest.raises(ValueError):

        set_availability_rule_enabled(
            students[0],
            period.period_id,
            rule.availability_rule_id,
            "yes"
        )


def test_delete_availability(students, period):

    rule = create_weekly_rule(
        students[0],
        period.period_id
    )

    rule_id = rule.availability_rule_id

    delete_availability_rule(
        students[0],
        period.period_id,
        rule_id
    )

    assert db.session.get(
        AvailabilityRule,
        rule_id
    ) is None

    assert period.input_revision == 3


# ========================================
# RETRIEVE AVAILABILITY
# ========================================

def test_list_availability(students, period):

    create_weekly_rule(
        students[0],
        period.period_id
    )

    create_weekly_rule(
        students[0],
        period.period_id
    )

    rules = get_availability_rules(
        students[0],
        period.period_id
    )

    assert len(rules) == 2


def test_enabled_rules_only(students, period):

    first = create_weekly_rule(
        students[0],
        period.period_id
    )

    second = create_weekly_rule(
        students[0],
        period.period_id
    )

    set_availability_rule_enabled(
        students[0],
        period.period_id,
        second.availability_rule_id,
        False
    )

    rules = get_availability_rules(
        students[0],
        period.period_id,
        enabled_only=True
    )

    assert len(rules) == 1

    assert rules[0].availability_rule_id == (
        first.availability_rule_id
    )


# ========================================
# OWNERSHIP AND SECURITY
# ========================================

def test_another_student_cannot_create(
    students,
    period
):

    with pytest.raises(ValueError):

        create_weekly_rule(
            students[1],
            period.period_id
        )


def test_another_student_cannot_view(
    students,
    period
):

    create_weekly_rule(
        students[0],
        period.period_id
    )

    assert get_availability_rules(
        students[1],
        period.period_id
    ) == []


def test_another_student_cannot_disable(
    students,
    period
):

    rule = create_weekly_rule(
        students[0],
        period.period_id
    )

    with pytest.raises(ValueError):

        set_availability_rule_enabled(
            students[1],
            period.period_id,
            rule.availability_rule_id,
            False
        )

    assert rule.is_enabled is True


def test_another_student_cannot_delete(
    students,
    period
):

    rule = create_weekly_rule(
        students[0],
        period.period_id
    )

    with pytest.raises(ValueError):

        delete_availability_rule(
            students[1],
            period.period_id,
            rule.availability_rule_id
        )


def test_active_period_availability_restricted(
    students,
    period
):

    activate_planning_period(
        students[0],
        period.period_id
    )

    with pytest.raises(ValueError):

        create_weekly_rule(
            students[0],
            period.period_id
        )
