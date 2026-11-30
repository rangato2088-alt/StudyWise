
from datetime import (
    datetime,
    timedelta,
    timezone
)

from zoneinfo import (
    ZoneInfo,
    ZoneInfoNotFoundError
)

from sqlalchemy import select

from app.extensions import db

from app.models.user_preference import UserPreference
from app.models.planning_period import PlanningPeriod
from app.models.availability_rule import AvailabilityRule
from app.models.availability_occurrence import AvailabilityOccurrence

from app.services.planning_period_service import (
    lock_student,
    lock_owned_period
)

from app.services.availability_service import (
    validate_availability_rule
)

from app.services.capacity_service import (
    build_capacity_summary
)


# ========================================
# GET STUDENT TIMEZONE
# ========================================

def get_student_timezone(user_id):

    preferences = db.session.get(
        UserPreference,
        user_id
    )

    timezone_name = (
        preferences.timezone_name
        if preferences is not None
        else "UTC"
    )

    try:

        return ZoneInfo(timezone_name)

    except (ZoneInfoNotFoundError, ValueError):

        raise ValueError(
            "Invalid student timezone."
        )


# ========================================
# CONVERT LOCAL TIME TO UTC
# ========================================

def local_to_utc(local_date, local_time, student_timezone):

    naive_datetime = datetime.combine(
        local_date,
        local_time
    )

    candidates = set()

    for fold in (0, 1):

        local_datetime = naive_datetime.replace(
            tzinfo=student_timezone,
            fold=fold
        )

        utc_datetime = local_datetime.astimezone(
            timezone.utc
        )

        round_trip = utc_datetime.astimezone(
            student_timezone
        ).replace(tzinfo=None)

        if round_trip == naive_datetime:

            candidates.add(utc_datetime)

    if not candidates:

        raise ValueError(
            "The selected local time does not exist "
            "because of a timezone transition."
        )

    if len(candidates) > 1:

        raise ValueError(
            "The selected local time is ambiguous "
            "because of a timezone transition."
        )

    return next(iter(candidates)).replace(
        tzinfo=None
    )


# ========================================
# GENERATE APPLICABLE RULE DATES
# ========================================

def get_rule_dates(period, rule):

    if not rule.is_enabled:

        return []

    if rule.rule_kind == "ONE_DATE":

        if (
            period.start_date
            <= rule.specific_local_date
            <= period.end_date
        ):

            return [rule.specific_local_date]

        return []

    if rule.rule_kind != "WEEKLY":

        raise ValueError(
            "Invalid availability rule type."
        )

    first_date = max(
        period.start_date,
        rule.valid_from_date or period.start_date
    )

    last_date = min(
        period.end_date,
        rule.valid_to_date or period.end_date
    )

    if first_date > last_date:

        return []

    offset = (
        rule.iso_weekday - first_date.isoweekday()
    ) % 7

    if offset > (last_date - first_date).days:

        return []

    current_date = first_date + timedelta(
        days=offset
    )

    dates = []

    while current_date <= last_date:

        dates.append(current_date)

        if (last_date - current_date).days < 7:

            break

        current_date += timedelta(days=7)

    return dates


# ========================================
# GENERATE OCCURRENCES FOR ONE RULE
# ========================================

def generate_rule_occurrences(
    period,
    rule,
    student_timezone
):

    if not rule.is_enabled:

        return []

    validate_availability_rule(
        period=period,
        rule_kind=rule.rule_kind,
        start_local_time=rule.start_local_time,
        end_local_time=rule.end_local_time,
        specific_local_date=rule.specific_local_date,
        iso_weekday=rule.iso_weekday,
        valid_from_date=rule.valid_from_date,
        valid_to_date=rule.valid_to_date
    )

    occurrences = []

    for local_date in get_rule_dates(period, rule):

        start_at_utc = local_to_utc(
            local_date,
            rule.start_local_time,
            student_timezone
        )

        end_at_utc = local_to_utc(
            local_date,
            rule.end_local_time,
            student_timezone
        )

        if end_at_utc <= start_at_utc:

            raise ValueError(
                "Invalid generated availability interval."
            )

        occurrences.append({

            "availability_rule_id":
                rule.availability_rule_id,

            "local_date":
                local_date,

            "start_at_utc":
                start_at_utc,

            "end_at_utc":
                end_at_utc
        })

    return occurrences


# ========================================
# REBUILD STORED AVAILABILITY OCCURRENCES
# ========================================

def regenerate_availability_occurrences(
    user_id,
    period_id
):

    try:

        lock_student(user_id)

        period = lock_owned_period(
            user_id,
            period_id
        )

        if period.period_status != "DRAFT":

            raise ValueError(
                "Only draft availability "
                "can currently be regenerated."
            )

        student_timezone = get_student_timezone(
            user_id
        )

        rules = db.session.execute(
            select(AvailabilityRule)
            .where(
                AvailabilityRule.period_id == period_id
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        ).scalars().all()

        generated = []

        for rule in rules:

            generated.extend(
                generate_rule_occurrences(
                    period,
                    rule,
                    student_timezone
                )
            )

        rule_ids = [
            rule.availability_rule_id
            for rule in rules
        ]

        if rule_ids:

            AvailabilityOccurrence.query.filter(
                AvailabilityOccurrence
                .availability_rule_id.in_(rule_ids)
            ).delete(
                synchronize_session=False
            )

        for occurrence_data in generated:

            occurrence = AvailabilityOccurrence(
                **occurrence_data
            )

            db.session.add(occurrence)

        db.session.commit()

        return len(generated)

    except Exception:

        db.session.rollback()

        raise


# ========================================
# GET STORED AVAILABILITY OCCURRENCES
# ========================================

def get_availability_occurrences(user_id, period_id):

    return AvailabilityOccurrence.query.join(
        AvailabilityRule,
        AvailabilityOccurrence.availability_rule_id
        == AvailabilityRule.availability_rule_id
    ).join(
        PlanningPeriod,
        AvailabilityRule.period_id
        == PlanningPeriod.period_id
    ).filter(
        PlanningPeriod.user_id == user_id,
        PlanningPeriod.period_id == period_id,
        AvailabilityRule.is_enabled.is_(True)
    ).order_by(
        AvailabilityOccurrence.start_at_utc.asc(),
        AvailabilityOccurrence.end_at_utc.asc()
    ).all()


# ========================================
# CALCULATE CURRENT PLANNING CAPACITY
# ========================================

def get_planning_capacity(
    user_id,
    period_id,
    remaining_only=True,
    now=None
):

    period = PlanningPeriod.query.filter_by(
        user_id=user_id,
        period_id=period_id
    ).first()

    if period is None:

        raise ValueError(
            "Planning period not found."
        )

    rules = AvailabilityRule.query.filter_by(
        period_id=period_id,
        is_enabled=True
    ).all()

    student_timezone = get_student_timezone(
        user_id
    )

    intervals = []

    for rule in rules:

        occurrences = generate_rule_occurrences(
            period,
            rule,
            student_timezone
        )

        for occurrence in occurrences:

            intervals.append((
                occurrence["start_at_utc"],
                occurrence["end_at_utc"]
            ))

    result = build_capacity_summary(
        intervals=intervals,
        allocation_percent=period.allocation_percent,
        remaining_only=remaining_only,
        now=now
    )

    result["availability_configured"] = bool(intervals)

    return result
