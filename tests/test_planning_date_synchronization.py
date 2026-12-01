
from datetime import datetime, time, timedelta, timezone
from uuid import uuid4

import pytest

from app import create_app
from app.extensions import db

from app.models.user import User
from app.models.user_preference import UserPreference
from app.models.planning_period import PlanningPeriod
from app.models.availability_rule import AvailabilityRule
from app.models.availability_occurrence import AvailabilityOccurrence

from app.services.registration_service import register_user

from app.services.planning_period_service import (
    create_planning_period,
    update_planning_period,
    get_student_today
)

from app.services.availability_service import (
    create_availability_rule
)

from app.services.availability_occurrence_service import (
    get_availability_occurrences,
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
def student(app):

    user = register_user(
        "Planning Date Test Student",
        f"dates_{uuid4().hex}@example.com",
        "StudyWise@Test2026!"
    )

    user_id = user.user_id

    try:

        user.email_verified_at_utc = (
            datetime.now(timezone.utc)
            .replace(tzinfo=None)
        )

        preferences = UserPreference(
            user_id=user_id,
            timezone_name="Asia/Colombo",
            study_style="25_5",
            temporary_25_5_trial=False
        )

        db.session.add(preferences)

        db.session.commit()

        yield user_id

    finally:

        db.session.rollback()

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

        user = db.session.get(User, user_id)

        if user is not None:

            db.session.delete(user)

        db.session.commit()


@pytest.fixture
def period(student):

    start = (
        get_student_today(student)
        + timedelta(days=7)
    )

    return create_planning_period(
        user_id=student,
        start_date=start,
        length_kind="14_DAYS",
        allocation_percent=80
    )


def create_weekly_rule(student, period):

    return create_availability_rule(
        user_id=student,
        period_id=period.period_id,
        rule_kind="WEEKLY",
        iso_weekday=1,
        start_local_time=time(8, 0),
        end_local_time=time(12, 0)
    )


def get_capacity(student, period):

    return get_planning_capacity(
        student,
        period.period_id,
        remaining_only=False
    )


# ========================================
# SHORTEN PLANNING PERIOD
# ========================================

def test_shorten_period(student, period):

    create_weekly_rule(student, period)

    update_planning_period(
        student,
        period.period_id,
        period.start_date,
        "7_DAYS",
        80
    )

    occurrences = get_availability_occurrences(
        student,
        period.period_id
    )

    assert len(occurrences) == 1

    assert period.input_revision == 3


def test_capacity_after_shortening(student, period):

    create_weekly_rule(student, period)

    update_planning_period(
        student,
        period.period_id,
        period.start_date,
        "7_DAYS",
        80
    )

    result = get_capacity(student, period)

    assert result["total_display"] == "4h 00m"

    assert result["normal_display"] == "3h 12m"

    assert result["reserve_display"] == "0h 48m"


# ========================================
# EXTEND PLANNING PERIOD
# ========================================

def test_extend_period(student, period):

    create_weekly_rule(student, period)

    start = period.start_date

    update_planning_period(
        student,
        period.period_id,
        start,
        "CUSTOM",
        80,
        custom_end_date=start + timedelta(days=27)
    )

    occurrences = get_availability_occurrences(
        student,
        period.period_id
    )

    assert len(occurrences) == 4

    assert get_capacity(
        student,
        period
    )["total_display"] == "16h 00m"


# ========================================
# CHANGE START DATE
# ========================================

def test_move_planning_period(student, period):

    create_weekly_rule(student, period)

    new_start = (
        period.start_date
        + timedelta(days=14)
    )

    update_planning_period(
        student,
        period.period_id,
        new_start,
        "14_DAYS",
        80
    )

    occurrences = get_availability_occurrences(
        student,
        period.period_id
    )

    assert len(occurrences) == 2

    for occurrence in occurrences:

        assert (
            period.start_date
            <= occurrence.local_date
            <= period.end_date
        )


# ========================================
# ALLOCATION CHANGE
# ========================================

def test_allocation_change(student, period):

    create_weekly_rule(student, period)

    update_planning_period(
        student,
        period.period_id,
        period.start_date,
        "14_DAYS",
        90
    )

    result = get_capacity(student, period)

    assert result["total_display"] == "8h 00m"

    assert result["normal_display"] == "7h 12m"

    assert result["reserve_display"] == "0h 48m"


def test_allocation_preserves_occurrences(
    student,
    period
):

    create_weekly_rule(student, period)

    original_ids = [
        item.occurrence_id
        for item in get_availability_occurrences(
            student,
            period.period_id
        )
    ]

    update_planning_period(
        student,
        period.period_id,
        period.start_date,
        "14_DAYS",
        70
    )

    updated_ids = [
        item.occurrence_id
        for item in get_availability_occurrences(
            student,
            period.period_id
        )
    ]

    assert original_ids == updated_ids


# ========================================
# INCOMPATIBLE AVAILABILITY PROTECTION
# ========================================

def test_incompatible_specific_date(
    student,
    period
):

    create_availability_rule(
        user_id=student,
        period_id=period.period_id,
        rule_kind="ONE_DATE",
        specific_local_date=period.end_date,
        start_local_time=time(8, 0),
        end_local_time=time(12, 0)
    )

    original_end = period.end_date

    with pytest.raises(ValueError):

        update_planning_period(
            student,
            period.period_id,
            period.start_date,
            "7_DAYS",
            80
        )

    assert period.end_date == original_end

    assert period.input_revision == 2

    assert len(
        get_availability_occurrences(
            student,
            period.period_id
        )
    ) == 1


def test_incompatible_weekly_date_range(
    student,
    period
):

    create_availability_rule(
        user_id=student,
        period_id=period.period_id,
        rule_kind="WEEKLY",
        iso_weekday=1,
        valid_from_date=period.start_date,
        valid_to_date=period.end_date,
        start_local_time=time(8, 0),
        end_local_time=time(12, 0)
    )

    original_end = period.end_date

    with pytest.raises(ValueError):

        update_planning_period(
            student,
            period.period_id,
            period.start_date,
            "7_DAYS",
            80
        )

    assert period.end_date == original_end

    assert len(
        get_availability_occurrences(
            student,
            period.period_id
        )
    ) == 2


# ========================================
# UNCHANGED INFORMATION
# ========================================

def test_unchanged_period(student, period):

    create_weekly_rule(student, period)

    original_revision = period.input_revision

    update_planning_period(
        student,
        period.period_id,
        period.start_date,
        "14_DAYS",
        80
    )

    assert period.input_revision == original_revision


# ========================================
# TRANSACTION ROLLBACK
# ========================================

def test_synchronization_failure(
    student,
    period,
    monkeypatch
):

    create_weekly_rule(student, period)

    original_end = period.end_date

    original_revision = period.input_revision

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

        update_planning_period(
            student,
            period.period_id,
            period.start_date,
            "7_DAYS",
            80
        )

    assert period.end_date == original_end

    assert period.input_revision == original_revision

    assert len(
        get_availability_occurrences(
            student,
            period.period_id
        )
    ) == 2


# ========================================
# PAST DATE PROTECTION
# ========================================

def test_cannot_create_past_period(student):

    yesterday = (
        get_student_today(student)
        - timedelta(days=1)
    )

    with pytest.raises(
        ValueError,
        match="cannot start in the past"
    ):

        create_planning_period(
            student,
            yesterday,
            "7_DAYS",
            80
        )


def test_cannot_update_to_past_date(
    student,
    period
):

    yesterday = (
        get_student_today(student)
        - timedelta(days=1)
    )

    original_start = period.start_date

    with pytest.raises(
        ValueError,
        match="cannot start in the past"
    ):

        update_planning_period(
            student,
            period.period_id,
            yesterday,
            "7_DAYS",
            80
        )

    assert period.start_date == original_start


def test_today_is_allowed(student):

    today = get_student_today(student)

    period = create_planning_period(
        student,
        today,
        "7_DAYS",
        80
    )

    assert period.start_date == today
