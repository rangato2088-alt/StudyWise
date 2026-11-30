
from datetime import (
    date,
    datetime,
    time,
    timedelta,
    timezone
)

from types import SimpleNamespace
from uuid import uuid4
from zoneinfo import ZoneInfo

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
    set_availability_rule_enabled
)

from app.services.availability_occurrence_service import (
    local_to_utc,
    get_rule_dates,
    generate_rule_occurrences,
    regenerate_availability_occurrences,
    get_availability_occurrences,
    get_planning_capacity
)


# ========================================
# UNIT TEST HELPERS
# ========================================

def sample_period():

    return SimpleNamespace(
        start_date=date(2026, 12, 7),
        end_date=date(2026, 12, 20)
    )


def sample_rule(**changes):

    values = {
        "availability_rule_id": 1,
        "rule_kind": "WEEKLY",
        "iso_weekday": 1,
        "specific_local_date": None,
        "start_local_time": time(8, 0),
        "end_local_time": time(12, 0),
        "valid_from_date": None,
        "valid_to_date": None,
        "is_enabled": True
    }

    values.update(changes)

    return SimpleNamespace(**values)


# ========================================
# TIMEZONE CONVERSION TESTS
# ========================================

def test_colombo_timezone():

    result = local_to_utc(
        date(2026, 12, 7),
        time(8, 0),
        ZoneInfo("Asia/Colombo")
    )

    assert result == datetime(
        2026, 12, 7, 2, 30
    )


def test_utc_timezone():

    result = local_to_utc(
        date(2026, 12, 7),
        time(8, 0),
        ZoneInfo("UTC")
    )

    assert result == datetime(
        2026, 12, 7, 8, 0
    )


def test_previous_utc_date():

    result = local_to_utc(
        date(2026, 12, 7),
        time(2, 0),
        ZoneInfo("Asia/Colombo")
    )

    assert result == datetime(
        2026, 12, 6, 20, 30
    )


def test_berlin_winter_timezone():

    result = local_to_utc(
        date(2026, 12, 7),
        time(8, 0),
        ZoneInfo("Europe/Berlin")
    )

    assert result == datetime(
        2026, 12, 7, 7, 0
    )


def test_berlin_summer_timezone():

    result = local_to_utc(
        date(2026, 7, 7),
        time(8, 0),
        ZoneInfo("Europe/Berlin")
    )

    assert result == datetime(
        2026, 7, 7, 6, 0
    )


def test_nonexistent_daylight_saving_time():

    with pytest.raises(ValueError):

        local_to_utc(
            date(2026, 3, 29),
            time(2, 30),
            ZoneInfo("Europe/Berlin")
        )


def test_ambiguous_daylight_saving_time():

    with pytest.raises(ValueError):

        local_to_utc(
            date(2026, 10, 25),
            time(2, 30),
            ZoneInfo("Europe/Berlin")
        )


# ========================================
# RULE DATE GENERATION TESTS
# ========================================

def test_weekly_mondays():

    dates = get_rule_dates(
        sample_period(),
        sample_rule()
    )

    assert dates == [
        date(2026, 12, 7),
        date(2026, 12, 14)
    ]


def test_weekly_sundays():

    dates = get_rule_dates(
        sample_period(),
        sample_rule(iso_weekday=7)
    )

    assert dates == [
        date(2026, 12, 13),
        date(2026, 12, 20)
    ]


def test_disabled_rule_dates():

    dates = get_rule_dates(
        sample_period(),
        sample_rule(is_enabled=False)
    )

    assert dates == []


def test_specific_date():

    rule = sample_rule(
        rule_kind="ONE_DATE",
        iso_weekday=None,
        specific_local_date=date(2026, 12, 10)
    )

    assert get_rule_dates(
        sample_period(),
        rule
    ) == [date(2026, 12, 10)]


def test_specific_date_outside_period():

    rule = sample_rule(
        rule_kind="ONE_DATE",
        iso_weekday=None,
        specific_local_date=date(2026, 12, 25)
    )

    assert get_rule_dates(
        sample_period(),
        rule
    ) == []


def test_weekly_date_range():

    rule = sample_rule(
        valid_from_date=date(2026, 12, 10),
        valid_to_date=date(2026, 12, 20)
    )

    assert get_rule_dates(
        sample_period(),
        rule
    ) == [date(2026, 12, 14)]


def test_no_matching_weekday():

    period = SimpleNamespace(
        start_date=date(2026, 12, 8),
        end_date=date(2026, 12, 9)
    )

    assert get_rule_dates(
        period,
        sample_rule()
    ) == []


# ========================================
# OCCURRENCE GENERATION TESTS
# ========================================

def test_generate_weekly_occurrences():

    result = generate_rule_occurrences(
        sample_period(),
        sample_rule(),
        ZoneInfo("Asia/Colombo")
    )

    assert len(result) == 2

    assert result[0]["local_date"] == (
        date(2026, 12, 7)
    )

    assert result[0]["start_at_utc"] == (
        datetime(2026, 12, 7, 2, 30)
    )

    assert result[0]["end_at_utc"] == (
        datetime(2026, 12, 7, 6, 30)
    )

    assert result[1]["local_date"] == (
        date(2026, 12, 14)
    )


def test_generate_disabled_occurrences():

    result = generate_rule_occurrences(
        sample_period(),
        sample_rule(is_enabled=False),
        ZoneInfo("UTC")
    )

    assert result == []


def test_generate_specific_date_occurrence():

    rule = sample_rule(
        rule_kind="ONE_DATE",
        iso_weekday=None,
        specific_local_date=date(2026, 12, 10)
    )

    result = generate_rule_occurrences(
        sample_period(),
        rule,
        ZoneInfo("UTC")
    )

    assert len(result) == 1

    assert result[0]["local_date"] == (
        date(2026, 12, 10)
    )


def test_generate_invalid_time_range():

    rule = sample_rule(
        start_local_time=time(12, 0),
        end_local_time=time(8, 0)
    )

    with pytest.raises(ValueError):

        generate_rule_occurrences(
            sample_period(),
            rule,
            ZoneInfo("UTC")
        )


# ========================================
# DATABASE TEST ENVIRONMENT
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
                "Occurrence Test Student",
                f"occurrence_{uuid4().hex}@example.com",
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
                    ).delete(
                        synchronize_session=False
                    )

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

            student = db.session.get(
                User,
                user_id
            )

            if student is not None:

                db.session.delete(student)

        db.session.commit()


@pytest.fixture
def period(students):

    start = (
        get_student_today(students[0])
        + timedelta(days=7)
    )

    return create_planning_period(
        user_id=students[0],
        start_date=start,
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


# ========================================
# DATABASE INTEGRATION TESTS
# ========================================

def test_store_occurrences(students, period):

    create_rule(
        students[0],
        period.period_id
    )

    count = regenerate_availability_occurrences(
        students[0],
        period.period_id
    )

    assert count == 2

    occurrences = get_availability_occurrences(
        students[0],
        period.period_id
    )

    assert len(occurrences) == 2


def test_regeneration_no_duplicates(
    students,
    period
):

    create_rule(
        students[0],
        period.period_id
    )

    for _ in range(2):

        regenerate_availability_occurrences(
            students[0],
            period.period_id
        )

    occurrences = get_availability_occurrences(
        students[0],
        period.period_id
    )

    assert len(occurrences) == 2


def test_disabled_rule_regeneration(
    students,
    period
):

    rule = create_rule(
        students[0],
        period.period_id
    )

    regenerate_availability_occurrences(
        students[0],
        period.period_id
    )

    set_availability_rule_enabled(
        students[0],
        period.period_id,
        rule.availability_rule_id,
        False
    )

    count = regenerate_availability_occurrences(
        students[0],
        period.period_id
    )

    assert count == 0

    assert AvailabilityOccurrence.query.filter_by(
        availability_rule_id=rule.availability_rule_id
    ).count() == 0


def test_occurrence_ownership(students, period):

    create_rule(
        students[0],
        period.period_id
    )

    regenerate_availability_occurrences(
        students[0],
        period.period_id
    )

    assert get_availability_occurrences(
        students[1],
        period.period_id
    ) == []


def test_unauthorized_regeneration(
    students,
    period
):

    with pytest.raises(ValueError):

        regenerate_availability_occurrences(
            students[1],
            period.period_id
        )


# ========================================
# REAL CAPACITY CALCULATION TESTS
# ========================================

def test_capacity_without_availability(
    students,
    period
):

    result = get_planning_capacity(
        students[0],
        period.period_id
    )

    assert result["total_minutes"] == 0

    assert result["availability_configured"] is False


def test_actual_planning_capacity(students, period):

    create_rule(
        students[0],
        period.period_id
    )

    result = get_planning_capacity(
        students[0],
        period.period_id,
        remaining_only=False
    )

    assert result["total_minutes"] == 480

    assert result["total_display"] == "8h 00m"

    assert result["normal_display"] == "6h 24m"

    assert result["reserve_display"] == "1h 36m"

    assert result["availability_configured"] is True


def test_overlapping_rules_capacity(
    students,
    period
):

    create_rule(
        students[0],
        period.period_id
    )

    create_availability_rule(
        user_id=students[0],
        period_id=period.period_id,
        rule_kind="WEEKLY",
        iso_weekday=1,
        start_local_time=time(10, 0),
        end_local_time=time(14, 0)
    )

    result = get_planning_capacity(
        students[0],
        period.period_id,
        remaining_only=False
    )

    assert result["total_minutes"] == 720

    assert result["total_display"] == "12h 00m"


def test_unauthorized_capacity(
    students,
    period
):

    with pytest.raises(ValueError):

        get_planning_capacity(
            students[1],
            period.period_id
        )


def test_remaining_capacity_excludes_past(
    students,
    period
):

    create_availability_rule(
        user_id=students[0],
        period_id=period.period_id,
        rule_kind="ONE_DATE",
        specific_local_date=period.start_date,
        start_local_time=time(8, 0),
        end_local_time=time(12, 0)
    )

    reference_time = datetime.combine(
        period.start_date,
        time(10, 0),
        tzinfo=ZoneInfo("Asia/Colombo")
    )

    result = get_planning_capacity(
        students[0],
        period.period_id,
        remaining_only=True,
        now=reference_time
    )

    assert result["total_display"] == "2h 00m"

    assert result["normal_display"] == "1h 36m"

    assert result["reserve_display"] == "0h 24m"
