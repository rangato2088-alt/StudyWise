
from datetime import datetime, timezone

from zoneinfo import (
    ZoneInfo,
    ZoneInfoNotFoundError
)

from sqlalchemy import select

from app.extensions import db

from app.models.user import User
from app.models.user_preference import UserPreference
from app.models.personalization_consent import (
    PersonalizationConsent
)


VALID_STUDY_STYLES = {
    "25_5",
    "35_10",
    "50_10",
    "UNSURE"
}

CONSENT_EXPLANATION_VERSION = "1.0"


# ========================================
# SYNCHRONISE TIMEZONE CHANGES
# ========================================

def synchronize_timezone_change(user_id):

    # Local imports prevent circular imports.

    from app.models.planning_period import (
        PlanningPeriod
    )

    from app.services.planning_period_service import (
        synchronize_period_availability
    )

    active_period = db.session.execute(
        select(PlanningPeriod)
        .where(
            PlanningPeriod.user_id == user_id,
            PlanningPeriod.period_status == "ACTIVE"
        )
        .with_for_update()
    ).scalar_one_or_none()

    if active_period is not None:

        raise ValueError(
            "Timezone changes are currently restricted "
            "while a planning period is active."
        )

    draft_periods = db.session.execute(
        select(PlanningPeriod)
        .where(
            PlanningPeriod.user_id == user_id,
            PlanningPeriod.period_status == "DRAFT"
        )
        .order_by(PlanningPeriod.period_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).scalars().all()

    for period in draft_periods:

        synchronize_period_availability(
            user_id,
            period
        )

        period.input_revision += 1


# ========================================
# SAVE STUDENT PREFERENCES
# ========================================

def save_student_preferences(
    user_id,
    timezone_name,
    study_style,
    temporary_trial,
    consent_granted
):

    timezone_name = timezone_name.strip()

    if (
        not timezone_name
        or len(timezone_name) > 64
    ):

        raise ValueError("Invalid timezone.")

    try:

        ZoneInfo(timezone_name)

    except (ZoneInfoNotFoundError, ValueError):

        raise ValueError("Invalid timezone.")

    if study_style not in VALID_STUDY_STYLES:

        raise ValueError("Invalid study style.")

    if type(temporary_trial) is not bool:

        raise ValueError(
            "Invalid trial selection."
        )

    if type(consent_granted) is not bool:

        raise ValueError(
            "Invalid consent selection."
        )

    if temporary_trial and study_style != "UNSURE":

        raise ValueError(
            "Temporary trial requires "
            "the UNSURE study style."
        )

    try:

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

            raise ValueError(
                "Account is not eligible."
            )

        current_time = datetime.now(
            timezone.utc
        ).replace(tzinfo=None)

        preferences = db.session.get(
            UserPreference,
            user_id
        )

        previous_timezone = (
            preferences.timezone_name
            if preferences is not None
            else "UTC"
        )

        timezone_changed = (
            previous_timezone != timezone_name
        )

        if preferences is None:

            preferences = UserPreference(
                user_id=user_id
            )

            db.session.add(preferences)

        preferences.timezone_name = timezone_name

        preferences.study_style = study_style

        preferences.temporary_25_5_trial = (
            temporary_trial
        )

        preferences.updated_at_utc = current_time

        db.session.flush()

        if timezone_changed:

            synchronize_timezone_change(
                user_id
            )

        consent = PersonalizationConsent(
            user_id=user_id,
            consent_granted=consent_granted,
            explanation_version=(
                CONSENT_EXPLANATION_VERSION
            ),
            decided_at_utc=current_time
        )

        db.session.add(consent)

        db.session.commit()

    except Exception:

        db.session.rollback()

        raise


# ========================================
# CHECK ONBOARDING COMPLETION
# ========================================

def is_onboarding_complete(user_id):

    preferences = db.session.get(
        UserPreference,
        user_id
    )

    if preferences is None:

        return False

    consent = get_latest_consent(user_id)

    return consent is not None


# ========================================
# GET LATEST PERSONALISATION CONSENT
# ========================================

def get_latest_consent(user_id):

    return PersonalizationConsent.query.filter_by(
        user_id=user_id
    ).order_by(
        PersonalizationConsent.decided_at_utc.desc(),
        PersonalizationConsent.consent_id.desc()
    ).first()


# ========================================
# CHECK PERSONALISATION CONSENT
# ========================================

def has_personalization_consent(user_id):

    consent = get_latest_consent(user_id)

    return (
        consent is not None
        and bool(consent.consent_granted)
    )


# ========================================
# GET STUDENT PREFERENCES
# ========================================

def get_student_preferences(user_id):

    return db.session.get(
        UserPreference,
        user_id
    )
