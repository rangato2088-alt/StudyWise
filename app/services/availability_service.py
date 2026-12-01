
from datetime import date, time

from sqlalchemy import select

from app.extensions import db
from app.models.planning_period import PlanningPeriod
from app.models.availability_rule import AvailabilityRule
from app.models.availability_occurrence import (
    AvailabilityOccurrence
)

from app.services.planning_period_service import (
    lock_student,
    lock_owned_period,
    get_student_today
)


VALID_RULE_KINDS = {
    "ONE_DATE",
    "WEEKLY"
}


# ========================================
# VALIDATE AVAILABILITY TIME
# ========================================

def validate_time_range(start_time, end_time):

    if (
        type(start_time) is not time
        or type(end_time) is not time
    ):

        raise ValueError(
            "Invalid availability time."
        )

    if (
        start_time.tzinfo is not None
        or end_time.tzinfo is not None
    ):

        raise ValueError(
            "Availability must use local time."
        )

    if (
        start_time.second != 0
        or end_time.second != 0
        or start_time.microsecond != 0
        or end_time.microsecond != 0
    ):

        raise ValueError(
            "Availability must use whole minutes."
        )

    if end_time <= start_time:

        raise ValueError(
            "End time must be after start time."
        )


# ========================================
# VALIDATE AVAILABILITY DATE
# ========================================

def validate_period_date(period, selected_date):

    if type(selected_date) is not date:

        raise ValueError(
            "Invalid availability date."
        )

    if not (
        period.start_date
        <= selected_date
        <= period.end_date
    ):

        raise ValueError(
            "Availability must be within "
            "the planning period."
        )


# ========================================
# VALIDATE AVAILABILITY RULE
# ========================================

def validate_availability_rule(
    period,
    rule_kind,
    start_local_time,
    end_local_time,
    specific_local_date=None,
    iso_weekday=None,
    valid_from_date=None,
    valid_to_date=None
):

    if rule_kind not in VALID_RULE_KINDS:

        raise ValueError(
            "Invalid availability rule type."
        )

    validate_time_range(
        start_local_time,
        end_local_time
    )

    if rule_kind == "ONE_DATE":

        validate_period_date(
            period,
            specific_local_date
        )

        if iso_weekday is not None:

            raise ValueError(
                "Specific-date availability "
                "cannot contain a weekday."
            )

        if (
            valid_from_date is not None
            or valid_to_date is not None
        ):

            raise ValueError(
                "Specific-date availability "
                "cannot contain a repeating date range."
            )

    if rule_kind == "WEEKLY":

        if specific_local_date is not None:

            raise ValueError(
                "Weekly availability cannot "
                "contain a specific date."
            )

        if (
            type(iso_weekday) is not int
            or not 1 <= iso_weekday <= 7
        ):

            raise ValueError(
                "Weekday must be between 1 and 7."
            )

        if valid_from_date is not None:

            validate_period_date(
                period,
                valid_from_date
            )

        if valid_to_date is not None:

            validate_period_date(
                period,
                valid_to_date
            )

        if (
            valid_from_date is not None
            and valid_to_date is not None
            and valid_to_date < valid_from_date
        ):

            raise ValueError(
                "Invalid weekly availability date range."
            )


# ========================================
# PREVENT PAST SPECIFIC-DATE RULES
# ========================================

def validate_new_availability_date(
    user_id,
    rule_kind,
    specific_local_date
):

    if (
        rule_kind == "ONE_DATE"
        and specific_local_date is not None
        and specific_local_date < get_student_today(user_id)
    ):

        raise ValueError(
            "Availability cannot be added "
            "for a past date."
        )


# ========================================
# VALIDATE EDITABLE PERIOD
# ========================================

def ensure_editable_period(period):

    if period.period_status != "DRAFT":

        raise ValueError(
            "Availability can currently be "
            "configured only in draft periods."
        )


# ========================================
# DELETE STORED RULE OCCURRENCES
# ========================================

def clear_rule_occurrences(rule_id):

    AvailabilityOccurrence.query.filter_by(
        availability_rule_id=rule_id
    ).delete(
        synchronize_session="fetch"
    )


# ========================================
# AUTOMATIC RULE SYNCHRONISATION
# ========================================

def synchronize_rule_occurrences(
    user_id,
    period,
    rule
):

    from app.services.availability_occurrence_service import (
        get_student_timezone,
        generate_rule_occurrences
    )

    student_timezone = get_student_timezone(
        user_id
    )

    generated = generate_rule_occurrences(
        period,
        rule,
        student_timezone
    )

    clear_rule_occurrences(
        rule.availability_rule_id
    )

    for occurrence_data in generated:

        db.session.add(
            AvailabilityOccurrence(
                **occurrence_data
            )
        )

    db.session.flush()

    return len(generated)


# ========================================
# CREATE AVAILABILITY RULE
# ========================================

def create_availability_rule(
    user_id,
    period_id,
    rule_kind,
    start_local_time,
    end_local_time,
    specific_local_date=None,
    iso_weekday=None,
    valid_from_date=None,
    valid_to_date=None
):

    try:

        lock_student(user_id)

        period = lock_owned_period(
            user_id,
            period_id
        )

        ensure_editable_period(period)

        validate_availability_rule(
            period=period,
            rule_kind=rule_kind,
            start_local_time=start_local_time,
            end_local_time=end_local_time,
            specific_local_date=specific_local_date,
            iso_weekday=iso_weekday,
            valid_from_date=valid_from_date,
            valid_to_date=valid_to_date
        )

        validate_new_availability_date(
            user_id,
            rule_kind,
            specific_local_date
        )

        rule = AvailabilityRule(
            period_id=period_id,
            rule_kind=rule_kind,
            specific_local_date=specific_local_date,
            iso_weekday=iso_weekday,
            start_local_time=start_local_time,
            end_local_time=end_local_time,
            valid_from_date=valid_from_date,
            valid_to_date=valid_to_date,
            is_enabled=True
        )

        db.session.add(rule)
        db.session.flush()

        synchronize_rule_occurrences(
            user_id,
            period,
            rule
        )

        period.input_revision += 1

        db.session.commit()

        return rule

    except Exception:

        db.session.rollback()

        raise


# ========================================
# GET ALL STUDENT AVAILABILITY RULES
# ========================================

def get_availability_rules(
    user_id,
    period_id,
    enabled_only=False
):

    query = AvailabilityRule.query.join(
        PlanningPeriod,
        AvailabilityRule.period_id
        == PlanningPeriod.period_id
    ).filter(
        PlanningPeriod.user_id == user_id,
        PlanningPeriod.period_id == period_id
    )

    if enabled_only:

        query = query.filter(
            AvailabilityRule.is_enabled.is_(True)
        )

    return query.order_by(
        AvailabilityRule.availability_rule_id.asc()
    ).all()


# ========================================
# GET ONE OWNED AVAILABILITY RULE
# ========================================

def get_availability_rule(
    user_id,
    period_id,
    rule_id
):

    return AvailabilityRule.query.join(
        PlanningPeriod,
        AvailabilityRule.period_id
        == PlanningPeriod.period_id
    ).filter(
        PlanningPeriod.user_id == user_id,
        PlanningPeriod.period_id == period_id,
        AvailabilityRule.availability_rule_id
        == rule_id
    ).first()


# ========================================
# LOCK OWNED AVAILABILITY RULE
# ========================================

def lock_availability_rule(period_id, rule_id):

    rule = db.session.execute(
        select(AvailabilityRule)
        .where(
            AvailabilityRule.period_id == period_id,
            AvailabilityRule.availability_rule_id
            == rule_id
        )
        .with_for_update()
        .execution_options(
            populate_existing=True
        )
    ).scalar_one_or_none()

    if rule is None:

        raise ValueError(
            "Availability rule not found."
        )

    return rule


# ========================================
# UPDATE EXISTING AVAILABILITY RULE
# ========================================

def update_availability_rule(
    user_id,
    period_id,
    rule_id,
    rule_kind,
    start_local_time,
    end_local_time,
    specific_local_date=None,
    iso_weekday=None,
    valid_from_date=None,
    valid_to_date=None
):

    try:

        lock_student(user_id)

        period = lock_owned_period(
            user_id,
            period_id
        )

        ensure_editable_period(period)

        rule = lock_availability_rule(
            period_id,
            rule_id
        )

        validate_availability_rule(
            period=period,
            rule_kind=rule_kind,
            start_local_time=start_local_time,
            end_local_time=end_local_time,
            specific_local_date=specific_local_date,
            iso_weekday=iso_weekday,
            valid_from_date=valid_from_date,
            valid_to_date=valid_to_date
        )

        validate_new_availability_date(
            user_id,
            rule_kind,
            specific_local_date
        )

        updated_values = {
            "rule_kind": rule_kind,
            "start_local_time": start_local_time,
            "end_local_time": end_local_time,
            "specific_local_date": specific_local_date,
            "iso_weekday": iso_weekday,
            "valid_from_date": valid_from_date,
            "valid_to_date": valid_to_date
        }

        changed = any(
            getattr(rule, field) != value
            for field, value in updated_values.items()
        )

        if changed:

            for field, value in updated_values.items():

                setattr(
                    rule,
                    field,
                    value
                )

            synchronize_rule_occurrences(
                user_id,
                period,
                rule
            )

            period.input_revision += 1

        db.session.commit()

        return rule

    except Exception:

        db.session.rollback()

        raise


# ========================================
# ENABLE OR DISABLE AVAILABILITY
# ========================================

def set_availability_rule_enabled(
    user_id,
    period_id,
    rule_id,
    is_enabled
):

    if type(is_enabled) is not bool:

        raise ValueError(
            "Invalid availability status."
        )

    try:

        lock_student(user_id)

        period = lock_owned_period(
            user_id,
            period_id
        )

        ensure_editable_period(period)

        rule = lock_availability_rule(
            period_id,
            rule_id
        )

        if bool(rule.is_enabled) != is_enabled:

            rule.is_enabled = is_enabled

            synchronize_rule_occurrences(
                user_id,
                period,
                rule
            )

            period.input_revision += 1

        db.session.commit()

        return rule

    except Exception:

        db.session.rollback()

        raise


# ========================================
# DELETE AVAILABILITY RULE
# ========================================

def delete_availability_rule(
    user_id,
    period_id,
    rule_id
):

    try:

        lock_student(user_id)

        period = lock_owned_period(
            user_id,
            period_id
        )

        ensure_editable_period(period)

        rule = lock_availability_rule(
            period_id,
            rule_id
        )

        clear_rule_occurrences(
            rule.availability_rule_id
        )

        db.session.delete(rule)

        period.input_revision += 1

        db.session.commit()

    except Exception:

        db.session.rollback()

        raise
