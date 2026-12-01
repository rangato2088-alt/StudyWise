
from datetime import datetime, time, timedelta, timezone
from uuid import uuid4

import pytest

from app import create_app
from app.extensions import db

from app.models.user import User
from app.models.user_preference import UserPreference
from app.models.planning_period import PlanningPeriod
from app.models.availability_rule import AvailabilityRule
from app.models.availability_occurrence import (
    AvailabilityOccurrence
)

from app.services.registration_service import register_user

from app.services.planning_period_service import (
    create_planning_period,
    activate_planning_period,
    close_planning_period,
    get_student_today
)

from app.services.availability_service import (
    create_availability_rule,
    get_availability_rule,
    update_availability_rule,
    set_availability_rule_enabled
)

from app.services.availability_occurrence_service import (
    get_planning_capacity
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
                "Availability Editing Test Student",
                f"editing_{uuid4().hex}@example.com",
                "StudyWise@Test2026!"
            )

            student_ids.append(student.user_id)

            student.email_verified_at_utc = (
                datetime.now(timezone.utc)
                .replace(tzinfo=None)
            )

            preferences = UserPreference(
                user_id=student.user_id,
                timezone_name="Asia/Colombo",
                study_style="25_5",
                temporary_25_5_trial=False
            )

            db.session.add(preferences)
            db.session.commit()

        yield student_ids

    finally:

        db.session.rollback()

        for user_id in student_ids:

            periods = PlanningPeriod.query.filter_by(
                user_id=user_id
            ).all()

            for period in periods:

                rules = AvailabilityRule.query.filter_by(
                    period_id=period.period_id
                ).all()

                for rule in rules:

                    AvailabilityOccurrence.query.filter_by(
                        availability_rule_id=(
                            rule.availability_rule_id
                        )
                    ).delete(synchronize_session=False)

                    db.session.delete(rule)

                db.session.flush()

                db.session.delete(period)

            db.session.flush()

            preferences = db.session.get(
                UserPreference,
                user_id
            )

            if preferences is not None:

                db.session.delete(preferences)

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


@pytest.fixture
def rule(students, period):

    return create_availability_rule(
        user_id=students[0],
        period_id=period.period_id,
        rule_kind="WEEKLY",
        iso_weekday=1,
        start_local_time=time(8, 0),
        end_local_time=time(12, 0)
    )


# ========================================
# HELPER FUNCTIONS
# ========================================

def edit_rule(students, period, rule, **changes):

    values = {

        "user_id": students[0],

        "period_id": period.period_id,

        "rule_id": rule.availability_rule_id,

        "rule_kind": rule.rule_kind,

        "iso_weekday": rule.iso_weekday,

        "specific_local_date": rule.specific_local_date,

        "start_local_time": rule.start_local_time,

        "end_local_time": rule.end_local_time,

        "valid_from_date": rule.valid_from_date,

        "valid_to_date": rule.valid_to_date

    }

    values.update(changes)

    return update_availability_rule(**values)


def get_occurrences(rule):

    return AvailabilityOccurrence.query.filter_by(
        availability_rule_id=rule.availability_rule_id
    ).order_by(
        AvailabilityOccurrence.start_at_utc
    ).all()


# ========================================
# EDIT STUDY TIMES
# ========================================

def test_edit_start_time(students, period, rule):

    updated = edit_rule(
        students,
        period,
        rule,
        start_local_time=time(9, 0)
    )

    assert updated.start_local_time == time(9, 0)


def test_edit_end_time(students, period, rule):

    updated = edit_rule(
        students,
        period,
        rule,
        end_local_time=time(14, 0)
    )

    assert updated.end_local_time == time(14, 0)


def test_edit_preserves_rule_id(students, period, rule):

    original_id = rule.availability_rule_id

    updated = edit_rule(
        students,
        period,
        rule,
        start_local_time=time(9, 0)
    )

    assert updated.availability_rule_id == original_id


def test_edit_synchronizes_occurrences(
    students,
    period,
    rule
):

    updated = edit_rule(
        students,
        period,
        rule,
        start_local_time=time(9, 0)
    )

    occurrences = get_occurrences(updated)

    assert len(occurrences) == 2

    for occurrence in occurrences:

        assert occurrence.start_at_utc.time() == (
            time(3, 30)
        )

        assert occurrence.end_at_utc.time() == (
            time(6, 30)
        )


def test_edit_updates_capacity(students, period, rule):

    edit_rule(
        students,
        period,
        rule,
        start_local_time=time(9, 0)
    )

    capacity = get_planning_capacity(
        students[0],
        period.period_id,
        remaining_only=False
    )

    assert capacity["total_display"] == "6h 00m"

    assert capacity["normal_display"] == "4h 48m"

    assert capacity["reserve_display"] == "1h 12m"


# ========================================
# CHANGE WEEKDAY AND DATE RANGE
# ========================================

def test_edit_weekday(students, period, rule):

    updated = edit_rule(
        students,
        period,
        rule,
        iso_weekday=3
    )

    assert updated.iso_weekday == 3

    occurrences = get_occurrences(updated)

    assert len(occurrences) == 2

    for occurrence in occurrences:

        assert occurrence.local_date.isoweekday() == 3


def test_edit_weekly_date_range(students, period, rule):

    updated = edit_rule(
        students,
        period,
        rule,
        valid_from_date=period.start_date,
        valid_to_date=period.start_date + timedelta(days=6)
    )

    assert len(get_occurrences(updated)) == 1


# ========================================
# CHANGE RULE TYPES
# ========================================

def test_convert_weekly_to_specific_date(
    students,
    period,
    rule
):

    updated = edit_rule(
        students,
        period,
        rule,
        rule_kind="ONE_DATE",
        iso_weekday=None,
        specific_local_date=period.start_date
    )

    assert updated.rule_kind == "ONE_DATE"

    assert updated.iso_weekday is None

    occurrences = get_occurrences(updated)

    assert len(occurrences) == 1

    assert occurrences[0].local_date == (
        period.start_date
    )


def test_convert_specific_date_to_weekly(
    students,
    period,
    rule
):

    edit_rule(
        students,
        period,
        rule,
        rule_kind="ONE_DATE",
        iso_weekday=None,
        specific_local_date=period.start_date
    )

    updated = edit_rule(
        students,
        period,
        rule,
        rule_kind="WEEKLY",
        specific_local_date=None,
        iso_weekday=5
    )

    assert updated.rule_kind == "WEEKLY"

    assert updated.specific_local_date is None

    assert len(get_occurrences(updated)) == 2


def test_edit_specific_date(students, period, rule):

    edit_rule(
        students,
        period,
        rule,
        rule_kind="ONE_DATE",
        iso_weekday=None,
        specific_local_date=period.start_date
    )

    new_date = period.start_date + timedelta(days=2)

    updated = edit_rule(
        students,
        period,
        rule,
        specific_local_date=new_date
    )

    occurrences = get_occurrences(updated)

    assert len(occurrences) == 1

    assert occurrences[0].local_date == new_date


# ========================================
# INPUT REVISION AND STATUS
# ========================================

def test_edit_increments_revision(
    students,
    period,
    rule
):

    original_revision = period.input_revision

    edit_rule(
        students,
        period,
        rule,
        start_local_time=time(9, 0)
    )

    assert period.input_revision == (
        original_revision + 1
    )


def test_unchanged_rule_preserves_revision(
    students,
    period,
    rule
):

    original_revision = period.input_revision

    original_ids = [
        occurrence.occurrence_id
        for occurrence in get_occurrences(rule)
    ]

    updated = edit_rule(
        students,
        period,
        rule
    )

    assert period.input_revision == original_revision

    assert [
        occurrence.occurrence_id
        for occurrence in get_occurrences(updated)
    ] == original_ids


def test_edit_disabled_rule(students, period, rule):

    set_availability_rule_enabled(
        students[0],
        period.period_id,
        rule.availability_rule_id,
        False
    )

    updated = edit_rule(
        students,
        period,
        rule,
        start_local_time=time(9, 0)
    )

    assert updated.is_enabled is False

    assert get_occurrences(updated) == []


def test_enable_edited_rule(students, period, rule):

    set_availability_rule_enabled(
        students[0],
        period.period_id,
        rule.availability_rule_id,
        False
    )

    edit_rule(
        students,
        period,
        rule,
        start_local_time=time(9, 0)
    )

    updated = set_availability_rule_enabled(
        students[0],
        period.period_id,
        rule.availability_rule_id,
        True
    )

    occurrences = get_occurrences(updated)

    assert len(occurrences) == 2

    for occurrence in occurrences:

        assert occurrence.start_at_utc.time() == (
            time(3, 30)
        )


# ========================================
# INVALID INPUT PROTECTION
# ========================================

@pytest.mark.parametrize(
    "changes",
    [
        {"start_local_time": time(13, 0)},
        {"end_local_time": time(8, 0)},
        {"iso_weekday": 0},
        {"iso_weekday": 8},
        {"rule_kind": "INVALID"}
    ]
)
def test_invalid_edit_rejected(
    students,
    period,
    rule,
    changes
):

    original_revision = period.input_revision

    with pytest.raises(ValueError):

        edit_rule(
            students,
            period,
            rule,
            **changes
        )

    assert rule.start_local_time == time(8, 0)

    assert rule.end_local_time == time(12, 0)

    assert period.input_revision == original_revision

    assert len(get_occurrences(rule)) == 2


def test_edit_date_outside_period(
    students,
    period,
    rule
):

    with pytest.raises(ValueError):

        edit_rule(
            students,
            period,
            rule,
            rule_kind="ONE_DATE",
            iso_weekday=None,
            specific_local_date=(
                period.end_date + timedelta(days=1)
            )
        )


# ========================================
# OWNERSHIP PROTECTION
# ========================================

def test_owner_can_retrieve_rule(
    students,
    period,
    rule
):

    result = get_availability_rule(
        students[0],
        period.period_id,
        rule.availability_rule_id
    )

    assert result is not None

    assert result.availability_rule_id == (
        rule.availability_rule_id
    )


def test_other_student_cannot_retrieve_rule(
    students,
    period,
    rule
):

    result = get_availability_rule(
        students[1],
        period.period_id,
        rule.availability_rule_id
    )

    assert result is None


def test_other_student_cannot_edit(
    students,
    period,
    rule
):

    with pytest.raises(ValueError):

        edit_rule(
            students,
            period,
            rule,
            user_id=students[1],
            start_local_time=time(9, 0)
        )

    assert rule.start_local_time == time(8, 0)


# ========================================
# READ-ONLY PERIOD PROTECTION
# ========================================

def test_active_period_cannot_edit(
    students,
    period,
    rule
):

    activate_planning_period(
        students[0],
        period.period_id
    )

    with pytest.raises(ValueError):

        edit_rule(
            students,
            period,
            rule,
            start_local_time=time(9, 0)
        )


def test_closed_period_cannot_edit(
    students,
    period,
    rule
):

    activate_planning_period(
        students[0],
        period.period_id
    )

    close_planning_period(
        students[0],
        period.period_id
    )

    with pytest.raises(ValueError):

        edit_rule(
            students,
            period,
            rule,
            start_local_time=time(9, 0)
        )


# ========================================
# TRANSACTION ROLLBACK
# ========================================

def test_failed_edit_rolls_back(
    students,
    period,
    rule,
    monkeypatch
):

    original_revision = period.input_revision

    original_intervals = [
        (
            occurrence.start_at_utc,
            occurrence.end_at_utc
        )
        for occurrence in get_occurrences(rule)
    ]

    def simulated_failure(*args, **kwargs):

        raise ValueError(
            "Simulated synchronization failure."
        )

    monkeypatch.setattr(
        "app.services.availability_service."
        "synchronize_rule_occurrences",
        simulated_failure
    )

    with pytest.raises(ValueError):

        edit_rule(
            students,
            period,
            rule,
            start_local_time=time(9, 0)
        )

    assert rule.start_local_time == time(8, 0)

    assert period.input_revision == original_revision

    updated_intervals = [
        (
            occurrence.start_at_utc,
            occurrence.end_at_utc
        )
        for occurrence in get_occurrences(rule)
    ]

    assert updated_intervals == original_intervals
