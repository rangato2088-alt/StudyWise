
from datetime import datetime, time, timedelta, timezone
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest

from app import create_app
from app.extensions import db

from app.models.user import User
from app.models.user_preference import UserPreference
from app.models.personalization_consent import (
    PersonalizationConsent
)
from app.models.planning_period import PlanningPeriod
from app.models.availability_rule import AvailabilityRule
from app.models.availability_occurrence import (
    AvailabilityOccurrence
)

from app.services.registration_service import register_user

from app.services.onboarding_service import (
    save_student_preferences,
    get_student_preferences,
    has_personalization_consent
)

from app.services.planning_period_service import (
    create_planning_period,
    activate_planning_period,
    close_planning_period,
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
        "Timezone Test Student",
        f"timezone_{uuid4().hex}@example.com",
        "StudyWise@Test2026!"
    )

    user_id = user.user_id

    try:

        user.email_verified_at_utc = (
            datetime.now(timezone.utc)
            .replace(tzinfo=None)
        )

        db.session.commit()

        save_student_preferences(
            user_id,
            "Asia/Colombo",
            "25_5",
            False,
            False
        )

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

        PersonalizationConsent.query.filter_by(
            user_id=user_id
        ).delete(synchronize_session=False)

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


def create_rule(student, period):

    return create_availability_rule(
        user_id=student,
        period_id=period.period_id,
        rule_kind="WEEKLY",
        iso_weekday=1,
        start_local_time=time(8, 0),
        end_local_time=time(12, 0)
    )


def change_timezone(student, timezone_name):

    save_student_preferences(
        student,
        timezone_name,
        "25_5",
        False,
        False
    )


def get_occurrences(student, period):

    return get_availability_occurrences(
        student,
        period.period_id
    )


# ========================================
# TIMEZONE CHANGE TESTS
# ========================================

def test_timezone_preference_updated(student):

    change_timezone(student, "Europe/Berlin")

    preferences = get_student_preferences(student)

    assert preferences.timezone_name == "Europe/Berlin"


def test_occurrences_updated_after_timezone_change(
    student,
    period
):

    create_rule(student, period)

    change_timezone(student, "Europe/Berlin")

    occurrences = get_occurrences(student, period)

    assert len(occurrences) == 2

    for occurrence in occurrences:

        expected = datetime.combine(
            occurrence.local_date,
            time(8, 0),
            tzinfo=ZoneInfo("Europe/Berlin")
        ).astimezone(timezone.utc).replace(tzinfo=None)

        assert occurrence.start_at_utc == expected


def test_local_study_time_preserved(
    student,
    period
):

    rule = create_rule(student, period)

    change_timezone(student, "Europe/Berlin")

    assert rule.start_local_time == time(8, 0)

    assert rule.end_local_time == time(12, 0)


def test_timezone_change_updates_revision(
    student,
    period
):

    create_rule(student, period)

    original_revision = period.input_revision

    change_timezone(student, "Europe/Berlin")

    assert period.input_revision == (
        original_revision + 1
    )


def test_same_timezone_preserves_revision(
    student,
    period
):

    create_rule(student, period)

    original_revision = period.input_revision

    change_timezone(student, "Asia/Colombo")

    assert period.input_revision == original_revision


def test_same_timezone_preserves_occurrences(
    student,
    period
):

    create_rule(student, period)

    original_ids = [
        occurrence.occurrence_id
        for occurrence in get_occurrences(
            student,
            period
        )
    ]

    change_timezone(student, "Asia/Colombo")

    updated_ids = [
        occurrence.occurrence_id
        for occurrence in get_occurrences(
            student,
            period
        )
    ]

    assert original_ids == updated_ids


# ========================================
# MULTIPLE DRAFT PERIODS
# ========================================

def test_multiple_draft_periods_updated(
    student,
    period
):

    create_rule(student, period)

    second_period = create_planning_period(
        user_id=student,
        start_date=period.end_date + timedelta(days=1),
        length_kind="7_DAYS",
        allocation_percent=80
    )

    create_rule(student, second_period)

    change_timezone(student, "UTC")

    for draft in (period, second_period):

        occurrences = get_occurrences(
            student,
            draft
        )

        assert len(occurrences) > 0

        for occurrence in occurrences:

            assert occurrence.start_at_utc.time() == (
                time(8, 0)
            )


# ========================================
# CAPACITY PRESERVATION
# ========================================

def test_capacity_preserved_after_timezone_change(
    student,
    period
):

    create_rule(student, period)

    change_timezone(student, "UTC")

    result = get_planning_capacity(
        student,
        period.period_id,
        remaining_only=False
    )

    assert result["total_display"] == "8h 00m"

    assert result["normal_display"] == "6h 24m"

    assert result["reserve_display"] == "1h 36m"


# ========================================
# ACTIVE PERIOD PROTECTION
# ========================================

def test_active_period_blocks_timezone_change(
    student,
    period
):

    create_rule(student, period)

    activate_planning_period(
        student,
        period.period_id
    )

    with pytest.raises(
        ValueError,
        match="Timezone changes"
    ):

        change_timezone(student, "Europe/Berlin")

    preferences = get_student_preferences(student)

    assert preferences.timezone_name == "Asia/Colombo"


def test_active_period_allows_consent_change(
    student,
    period
):

    activate_planning_period(
        student,
        period.period_id
    )

    save_student_preferences(
        student,
        "Asia/Colombo",
        "25_5",
        False,
        True
    )

    assert has_personalization_consent(student) is True


# ========================================
# CLOSED PERIOD PROTECTION
# ========================================

def test_closed_period_occurrences_preserved(
    student,
    period
):

    create_rule(student, period)

    activate_planning_period(
        student,
        period.period_id
    )

    close_planning_period(
        student,
        period.period_id
    )

    original_intervals = [
        (
            item.occurrence_id,
            item.start_at_utc,
            item.end_at_utc
        )
        for item in get_occurrences(student, period)
    ]

    change_timezone(student, "Europe/Berlin")

    updated_intervals = [
        (
            item.occurrence_id,
            item.start_at_utc,
            item.end_at_utc
        )
        for item in get_occurrences(student, period)
    ]

    assert original_intervals == updated_intervals


# ========================================
# INVALID TIMEZONE PROTECTION
# ========================================

def test_invalid_timezone_rejected(student):

    with pytest.raises(ValueError):

        change_timezone(
            student,
            "Invalid/Timezone"
        )

    preferences = get_student_preferences(student)

    assert preferences.timezone_name == "Asia/Colombo"


# ========================================
# TRANSACTION ROLLBACK
# ========================================

def test_timezone_failure_rolls_back(
    student,
    period,
    monkeypatch
):

    create_rule(student, period)

    original_revision = period.input_revision

    original_intervals = [
        (
            item.start_at_utc,
            item.end_at_utc
        )
        for item in get_occurrences(student, period)
    ]

    def simulated_failure(*args, **kwargs):

        raise ValueError(
            "Simulated timezone synchronization failure."
        )

    monkeypatch.setattr(
        "app.services.planning_period_service."
        "synchronize_period_availability",
        simulated_failure
    )

    with pytest.raises(ValueError):

        change_timezone(student, "Europe/Berlin")

    preferences = get_student_preferences(student)

    assert preferences.timezone_name == "Asia/Colombo"

    assert period.input_revision == original_revision

    updated_intervals = [
        (
            item.start_at_utc,
            item.end_at_utc
        )
        for item in get_occurrences(student, period)
    ]

    assert original_intervals == updated_intervals


# ========================================
# PERSONALISATION CONSENT PROTECTION
# ========================================

def test_timezone_change_preserves_consent_selection(
    student,
    period
):

    create_rule(student, period)

    save_student_preferences(
        student,
        "Europe/Berlin",
        "25_5",
        False,
        True
    )

    assert has_personalization_consent(student) is True


def test_timezone_failure_preserves_previous_consent(
    student,
    period,
    monkeypatch
):

    create_rule(student, period)

    def simulated_failure(*args, **kwargs):

        raise ValueError(
            "Simulated synchronization failure."
        )

    monkeypatch.setattr(
        "app.services.planning_period_service."
        "synchronize_period_availability",
        simulated_failure
    )

    with pytest.raises(ValueError):

        save_student_preferences(
            student,
            "Europe/Berlin",
            "25_5",
            False,
            True
        )

    assert has_personalization_consent(student) is False
