
from datetime import datetime, timezone
from uuid import uuid4

import pytest

from app import create_app
from app.extensions import db

from app.models.user import User
from app.models.user_preference import UserPreference
from app.models.personalization_consent import (
    PersonalizationConsent
)

from app.services.registration_service import register_user

from app.services.onboarding_service import (
    save_student_preferences,
    get_student_preferences,
    get_latest_consent,
    has_personalization_consent,
    is_onboarding_complete
)


@pytest.fixture
def app():

    app = create_app()
    app.config["TESTING"] = True

    with app.app_context():
        yield app


@pytest.fixture
def user(app):

    account = register_user(
        "Onboarding Test Student",
        f"onboarding-{uuid4().hex}@example.com",
        "StudyWise@Test2026!"
    )

    account.email_verified_at_utc = datetime.now(
        timezone.utc
    ).replace(tzinfo=None)

    db.session.commit()

    user_id = account.user_id

    yield account

    db.session.rollback()

    PersonalizationConsent.query.filter_by(
        user_id=user_id
    ).delete()

    UserPreference.query.filter_by(
        user_id=user_id
    ).delete()

    account = db.session.get(User, user_id)

    if account is not None:
        db.session.delete(account)

    db.session.commit()


def test_new_student_onboarding_incomplete(user):

    assert is_onboarding_complete(user.user_id) is False


@pytest.mark.parametrize(
    "study_style",
    ["25_5", "35_10", "50_10", "UNSURE"]
)
def test_valid_study_styles(user, study_style):

    save_student_preferences(
        user.user_id,
        "Asia/Colombo",
        study_style,
        False,
        False
    )

    preferences = get_student_preferences(user.user_id)

    assert preferences.study_style == study_style

    assert preferences.timezone_name == "Asia/Colombo"


def test_onboarding_completed(user):

    save_student_preferences(
        user.user_id,
        "Asia/Colombo",
        "25_5",
        False,
        False
    )

    assert is_onboarding_complete(user.user_id) is True


def test_temporary_trial(user):

    save_student_preferences(
        user.user_id,
        "Asia/Colombo",
        "UNSURE",
        True,
        False
    )

    preferences = get_student_preferences(user.user_id)

    assert preferences.study_style == "UNSURE"

    assert preferences.temporary_25_5_trial is True


def test_invalid_trial_selection(user):

    with pytest.raises(ValueError):

        save_student_preferences(
            user.user_id,
            "Asia/Colombo",
            "50_10",
            True,
            False
        )


def test_invalid_study_style(user):

    with pytest.raises(ValueError):

        save_student_preferences(
            user.user_id,
            "Asia/Colombo",
            "INVALID",
            False,
            False
        )


def test_invalid_timezone(user):

    with pytest.raises(ValueError):

        save_student_preferences(
            user.user_id,
            "Invalid/Timezone",
            "25_5",
            False,
            False
        )


def test_personalization_consent_granted(user):

    save_student_preferences(
        user.user_id,
        "Asia/Colombo",
        "35_10",
        False,
        True
    )

    assert has_personalization_consent(user.user_id) is True


def test_personalization_consent_declined(user):

    save_student_preferences(
        user.user_id,
        "Asia/Colombo",
        "35_10",
        False,
        False
    )

    assert has_personalization_consent(user.user_id) is False

    assert is_onboarding_complete(user.user_id) is True


def test_no_consent_record(user):

    assert has_personalization_consent(user.user_id) is False


def test_consent_revocation(user):

    save_student_preferences(
        user.user_id,
        "Asia/Colombo",
        "25_5",
        False,
        True
    )

    save_student_preferences(
        user.user_id,
        "Asia/Colombo",
        "25_5",
        False,
        False
    )

    assert has_personalization_consent(user.user_id) is False

    assert PersonalizationConsent.query.filter_by(
        user_id=user.user_id
    ).count() == 2


def test_update_student_preferences(user):

    save_student_preferences(
        user.user_id,
        "Asia/Colombo",
        "25_5",
        False,
        False
    )

    save_student_preferences(
        user.user_id,
        "Europe/Berlin",
        "50_10",
        False,
        False
    )

    preferences = get_student_preferences(user.user_id)

    assert preferences.study_style == "50_10"
    assert preferences.timezone_name == "Europe/Berlin"

    assert UserPreference.query.filter_by(
        user_id=user.user_id
    ).count() == 1


def test_consent_explanation_version(user):

    save_student_preferences(
        user.user_id,
        "Asia/Colombo",
        "25_5",
        False,
        True
    )

    consent = get_latest_consent(user.user_id)

    assert consent.explanation_version == "1.0"


def test_suspended_account_rejected(user):

    user.account_status = "SUSPENDED"

    db.session.commit()

    with pytest.raises(ValueError):

        save_student_preferences(
            user.user_id,
            "Asia/Colombo",
            "25_5",
            False,
            False
        )


def test_unverified_account_rejected(user):

    user.email_verified_at_utc = None

    db.session.commit()

    with pytest.raises(ValueError):

        save_student_preferences(
            user.user_id,
            "Asia/Colombo",
            "25_5",
            False,
            False
        )


@pytest.mark.parametrize(
    "trial, consent",
    [(1, False), (False, "yes")]
)
def test_invalid_boolean_values(user, trial, consent):

    with pytest.raises(ValueError):

        save_student_preferences(
            user.user_id,
            "Asia/Colombo",
            "UNSURE",
            trial,
            consent
        )
