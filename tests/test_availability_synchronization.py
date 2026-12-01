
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
    get_student_today
)

from app.services.availability_service import (
    create_availability_rule,
    set_availability_rule_enabled,
    delete_availability_rule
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
        "Synchronization Test Student",
        f"sync_{uuid4().hex}@example.com",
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

    start_date = (
        get_student_today(student)
        + timedelta(days=7)
    )

    return create_planning_period(
        user_id=student,
        start_date=start_date,
        length_kind="14_DAYS",
        allocation_percent=80
    )


def create_rule(user_id, period_id):

    return create_availability_rule(
        user_id=user_id,
        period_id=period_id,
        rule_kind="WEEKLY",
        iso_weekday=1,
        start_local_time=time(8, 0),
        end_local_time=time(12, 0)
    )


def occurrence_count(rule_id):

    return AvailabilityOccurrence.query.filter_by(
        availability_rule_id=rule_id
    ).count()


# ========================================
# AUTOMATIC CREATION TESTS
# ========================================

def test_automatic_weekly_occurrences(
    student,
    period
):

    rule = create_rule(
        student,
        period.period_id
    )

    assert occurrence_count(
        rule.availability_rule_id
    ) == 2


def test_automatic_specific_date_occurrence(
    student,
    period
):

    rule = create_availability_rule(
        user_id=student,
        period_id=period.period_id,
        rule_kind="ONE_DATE",
        specific_local_date=period.start_date,
        start_local_time=time(14, 0),
        end_local_time=time(17, 30)
    )

    assert occurrence_count(
        rule.availability_rule_id
    ) == 1


def test_automatic_occurrence_timezone(
    student,
    period
):

    create_rule(
        student,
        period.period_id
    )

    occurrences = get_availability_occurrences(
        student,
        period.period_id
    )

    assert len(occurrences) == 2

    for occurrence in occurrences:

        assert occurrence.start_at_utc.time() == (
            time(2, 30)
        )

        assert occurrence.end_at_utc.time() == (
            time(6, 30)
        )


# ========================================
# ENABLE AND DISABLE SYNCHRONIZATION
# ========================================

def test_disable_removes_occurrences(
    student,
    period
):

    rule = create_rule(
        student,
        period.period_id
    )

    rule_id = rule.availability_rule_id

    set_availability_rule_enabled(
        student,
        period.period_id,
        rule_id,
        False
    )

    assert occurrence_count(rule_id) == 0

    assert period.input_revision == 3


def test_enable_restores_occurrences(
    student,
    period
):

    rule = create_rule(
        student,
        period.period_id
    )

    rule_id = rule.availability_rule_id

    set_availability_rule_enabled(
        student,
        period.period_id,
        rule_id,
        False
    )

    set_availability_rule_enabled(
        student,
        period.period_id,
        rule_id,
        True
    )

    assert occurrence_count(rule_id) == 2

    assert period.input_revision == 4


def test_repeated_enable_no_duplicates(
    student,
    period
):

    rule = create_rule(
        student,
        period.period_id
    )

    rule_id = rule.availability_rule_id

    for _ in range(3):

        set_availability_rule_enabled(
            student,
            period.period_id,
            rule_id,
            True
        )

    assert occurrence_count(rule_id) == 2

    assert period.input_revision == 2


def test_repeated_disable_no_revision_change(
    student,
    period
):

    rule = create_rule(
        student,
        period.period_id
    )

    rule_id = rule.availability_rule_id

    for _ in range(3):

        set_availability_rule_enabled(
            student,
            period.period_id,
            rule_id,
            False
        )

    assert occurrence_count(rule_id) == 0

    assert period.input_revision == 3


# ========================================
# DELETION SYNCHRONIZATION
# ========================================

def test_delete_removes_occurrences(
    student,
    period
):

    rule = create_rule(
        student,
        period.period_id
    )

    rule_id = rule.availability_rule_id

    delete_availability_rule(
        student,
        period.period_id,
        rule_id
    )

    assert occurrence_count(rule_id) == 0

    assert db.session.get(
        AvailabilityRule,
        rule_id
    ) is None

    assert period.input_revision == 3


def test_other_rule_occurrences_preserved(
    student,
    period
):

    first = create_rule(
        student,
        period.period_id
    )

    second = create_rule(
        student,
        period.period_id
    )

    first_id = first.availability_rule_id
    second_id = second.availability_rule_id

    delete_availability_rule(
        student,
        period.period_id,
        first_id
    )

    assert occurrence_count(first_id) == 0

    assert occurrence_count(second_id) == 2


# ========================================
# AUTOMATIC CAPACITY UPDATES
# ========================================

def test_capacity_updates_after_creation(
    student,
    period
):

    create_rule(
        student,
        period.period_id
    )

    result = get_planning_capacity(
        student,
        period.period_id,
        remaining_only=False
    )

    assert result["total_display"] == "8h 00m"

    assert result["normal_display"] == "6h 24m"

    assert result["reserve_display"] == "1h 36m"


def test_capacity_updates_after_disable(
    student,
    period
):

    rule = create_rule(
        student,
        period.period_id
    )

    set_availability_rule_enabled(
        student,
        period.period_id,
        rule.availability_rule_id,
        False
    )

    result = get_planning_capacity(
        student,
        period.period_id,
        remaining_only=False
    )

    assert result["total_minutes"] == 0

    assert result["availability_configured"] is False


def test_capacity_updates_after_delete(
    student,
    period
):

    rule = create_rule(
        student,
        period.period_id
    )

    delete_availability_rule(
        student,
        period.period_id,
        rule.availability_rule_id
    )

    result = get_planning_capacity(
        student,
        period.period_id,
        remaining_only=False
    )

    assert result["total_minutes"] == 0


# ========================================
# TRANSACTION ROLLBACK TESTS
# ========================================

def test_failed_creation_rolls_back(
    student,
    period,
    monkeypatch
):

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

        create_rule(
            student,
            period.period_id
        )

    assert AvailabilityRule.query.filter_by(
        period_id=period.period_id
    ).count() == 0

    assert period.input_revision == 1


def test_failed_disable_rolls_back(
    student,
    period,
    monkeypatch
):

    rule = create_rule(
        student,
        period.period_id
    )

    rule_id = rule.availability_rule_id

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

        set_availability_rule_enabled(
            student,
            period.period_id,
            rule_id,
            False
        )

    saved_rule = db.session.get(
        AvailabilityRule,
        rule_id
    )

    assert saved_rule.is_enabled is True

    assert occurrence_count(rule_id) == 2

    assert period.input_revision == 2
