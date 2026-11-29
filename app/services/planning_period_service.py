
from calendar import monthrange
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.extensions import db
from app.models.user import User
from app.models.user_preference import UserPreference
from app.models.planning_period import PlanningPeriod


VALID_LENGTH_KINDS = {
    "7_DAYS",
    "14_DAYS",
    "CALENDAR_MONTH",
    "CUSTOM"
}

VALID_ALLOCATION_PERCENTAGES = {
    70, 80, 90, 100
}


# ========================================
# STUDENT LOCAL DATE
# ========================================

def get_student_today(user_id):

    preferences = db.session.get(
        UserPreference,
        user_id
    )

    timezone_name = (
        preferences.timezone_name
        if preferences is not None
        else "UTC"
    )

    return datetime.now(
        ZoneInfo(timezone_name)
    ).date()


# ========================================
# PREVENT PAST PLANNING DATES
# ========================================

def validate_start_date(user_id, start_date):

    if type(start_date) is not date:

        raise ValueError("Invalid start date.")

    if start_date < get_student_today(user_id):

        raise ValueError(
            "Planning periods cannot start in the past."
        )


# ========================================
# VALIDATE ALLOCATION
# ========================================

def validate_allocation(allocation_percent):

    if (
        type(allocation_percent) is not int
        or allocation_percent
        not in VALID_ALLOCATION_PERCENTAGES
    ):

        raise ValueError(
            "Allocation must be 70, 80, 90 or 100."
        )


# ========================================
# CALCULATE END DATE
# ========================================

def calculate_end_date(
    start_date,
    length_kind,
    custom_end_date=None
):

    if type(start_date) is not date:

        raise ValueError("Invalid start date.")

    if length_kind not in VALID_LENGTH_KINDS:

        raise ValueError(
            "Invalid planning period type."
        )

    try:

        if length_kind == "7_DAYS":

            return start_date + timedelta(days=6)

        if length_kind == "14_DAYS":

            return start_date + timedelta(days=13)

        if length_kind == "CALENDAR_MONTH":

            year = start_date.year
            month = start_date.month + 1

            if month == 13:

                month = 1
                year += 1

            last_day = monthrange(year, month)[1]

            if start_date.day > last_day:

                return date(year, month, last_day)

            next_month_date = date(
                year,
                month,
                start_date.day
            )

            return next_month_date - timedelta(days=1)

    except (OverflowError, ValueError):

        raise ValueError(
            "Planning period exceeds "
            "the supported date range."
        )

    if type(custom_end_date) is not date:

        raise ValueError(
            "A valid custom end date is required."
        )

    if custom_end_date < start_date:

        raise ValueError(
            "End date cannot be before start date."
        )

    return custom_end_date


# ========================================
# LOCK AND VALIDATE STUDENT
# ========================================

def lock_student(user_id):

    user = db.session.execute(
        select(User)
        .where(User.user_id == user_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).scalar_one_or_none()

    if (
        user is None
        or user.account_status != "ACTIVE"
        or user.email_verified_at_utc is None
    ):

        raise ValueError("Account is not eligible.")

    return user


# ========================================
# LOCK OWNED PLANNING PERIOD
# ========================================

def lock_owned_period(user_id, period_id):

    period = db.session.execute(
        select(PlanningPeriod)
        .where(
            PlanningPeriod.user_id == user_id,
            PlanningPeriod.period_id == period_id
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    ).scalar_one_or_none()

    if period is None:

        raise ValueError(
            "Planning period not found."
        )

    return period


# ========================================
# SYNCHRONISE AVAILABILITY AFTER DATE CHANGE
# ========================================

def synchronize_period_availability(
    user_id,
    period
):

    # Local imports prevent circular imports.

    from app.models.availability_rule import (
        AvailabilityRule
    )

    from app.services.availability_service import (
        validate_availability_rule,
        synchronize_rule_occurrences
    )

    rules = db.session.execute(
        select(AvailabilityRule)
        .where(
            AvailabilityRule.period_id
            == period.period_id
        )
        .with_for_update()
    ).scalars().all()

    # Validate all rules before regenerating.

    for rule in rules:

        try:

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

        except ValueError as error:

            raise ValueError(
                "Existing availability is incompatible "
                "with the new planning dates. "
                "Remove or replace the affected "
                "availability rules first."
            ) from error

    # Rebuild occurrences within the same transaction.

    for rule in rules:

        synchronize_rule_occurrences(
            user_id,
            period,
            rule
        )


# ========================================
# CREATE DRAFT PLANNING PERIOD
# ========================================

def create_planning_period(
    user_id,
    start_date,
    length_kind,
    allocation_percent,
    custom_end_date=None
):

    validate_allocation(allocation_percent)

    end_date = calculate_end_date(
        start_date,
        length_kind,
        custom_end_date
    )

    try:

        lock_student(user_id)

        validate_start_date(
            user_id,
            start_date
        )

        period = PlanningPeriod(
            user_id=user_id,
            start_date=start_date,
            end_date=end_date,
            length_kind=length_kind,
            allocation_percent=allocation_percent,
            period_status="DRAFT",
            input_revision=1
        )

        db.session.add(period)

        db.session.commit()

        return period

    except Exception:

        db.session.rollback()

        raise


# ========================================
# GET STUDENT'S PLANNING PERIODS
# ========================================

def get_planning_periods(user_id):

    return PlanningPeriod.query.filter_by(
        user_id=user_id
    ).order_by(
        PlanningPeriod.start_date.desc(),
        PlanningPeriod.period_id.desc()
    ).all()


# ========================================
# GET ONE OWNED PLANNING PERIOD
# ========================================

def get_planning_period(user_id, period_id):

    return PlanningPeriod.query.filter_by(
        user_id=user_id,
        period_id=period_id
    ).first()


# ========================================
# GET ACTIVE PLANNING PERIOD
# ========================================

def get_active_planning_period(user_id):

    return PlanningPeriod.query.filter_by(
        user_id=user_id,
        period_status="ACTIVE"
    ).first()


# ========================================
# CALCULATE PERIOD DAYS
# ========================================

def get_period_days(period):

    return (
        period.end_date - period.start_date
    ).days + 1


# ========================================
# UPDATE DRAFT PLANNING PERIOD
# ========================================

def update_planning_period(
    user_id,
    period_id,
    start_date,
    length_kind,
    allocation_percent,
    custom_end_date=None
):

    validate_allocation(allocation_percent)

    end_date = calculate_end_date(
        start_date,
        length_kind,
        custom_end_date
    )

    try:

        lock_student(user_id)

        period = lock_owned_period(
            user_id,
            period_id
        )

        if period.period_status != "DRAFT":

            raise ValueError(
                "Only draft planning periods "
                "can be edited here."
            )

        validate_start_date(
            user_id,
            start_date
        )

        dates_changed = (
            period.start_date != start_date
            or period.end_date != end_date
        )

        changed = (
            dates_changed
            or period.length_kind != length_kind
            or period.allocation_percent
            != allocation_percent
        )

        if changed:

            period.start_date = start_date
            period.end_date = end_date
            period.length_kind = length_kind
            period.allocation_percent = allocation_percent

            if dates_changed:

                synchronize_period_availability(
                    user_id,
                    period
                )

            period.input_revision += 1

        db.session.commit()

        return period

    except Exception:

        db.session.rollback()

        raise


# ========================================
# ACTIVATE PLANNING PERIOD
# ========================================

def activate_planning_period(user_id, period_id):

    try:

        lock_student(user_id)

        period = lock_owned_period(
            user_id,
            period_id
        )

        if period.period_status != "DRAFT":

            raise ValueError(
                "Only draft periods can be activated."
            )

        validate_start_date(
            user_id,
            period.start_date
        )

        existing_active = db.session.execute(
            select(PlanningPeriod)
            .where(
                PlanningPeriod.user_id == user_id,
                PlanningPeriod.period_status == "ACTIVE"
            )
            .with_for_update()
        ).scalar_one_or_none()

        if existing_active is not None:

            raise ValueError(
                "Close your existing active planning "
                "period before activating another."
            )

        period.period_status = "ACTIVE"

        period.input_revision += 1

        db.session.commit()

        return period

    except Exception:

        db.session.rollback()

        raise


# ========================================
# CLOSE PLANNING PERIOD
# ========================================

def close_planning_period(user_id, period_id):

    try:

        lock_student(user_id)

        period = lock_owned_period(
            user_id,
            period_id
        )

        if period.period_status != "ACTIVE":

            raise ValueError(
                "Only active periods can be closed."
            )

        period.period_status = "CLOSED"

        period.input_revision += 1

        db.session.commit()

        return period

    except Exception:

        db.session.rollback()

        raise
