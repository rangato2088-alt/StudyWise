
from datetime import datetime, timedelta, timezone

import pytest

from app.algorithms.missed_session_detector import (
    MissedSessionDetector
)


START = datetime(2026, 12, 1, 8, 0)

END = START + timedelta(minutes=25)


def assess(minute, **kwargs):

    return MissedSessionDetector.assess(

        START,

        END,

        START + timedelta(minutes=minute),

        **kwargs

    )


def test_upcoming_session():

    result = assess(-10)

    assert result.status == "UPCOMING"

    assert not result.recovery_required


def test_session_at_start():

    result = assess(0)

    assert result.status == "IN_WINDOW"


def test_session_in_progress_window():

    result = assess(15)

    assert result.status == "IN_WINDOW"

    assert not result.recovery_required


def test_session_at_end():

    result = assess(25)

    assert result.status == "MISSED"

    assert result.recovery_required


def test_missed_session():

    result = assess(60)

    assert result.status == "MISSED"

    assert result.recovery_required


def test_active_timer_not_missed():

    result = assess(
        60,
        session_states=["STARTED"]
    )

    assert result.status == "IN_PROGRESS"

    assert not result.recovery_required


def test_paused_timer_not_missed():

    result = assess(
        60,
        session_states=["PAUSED"]
    )

    assert result.status == "IN_PROGRESS"


def test_pending_review_not_missed():

    result = assess(
        60,
        session_states=["REVIEW_REQUIRED"]
    )

    assert result.status == "REVIEW_REQUIRED"


def test_verified_record_not_missed():

    result = assess(

        60,

        session_states=["FINALIZED"],

        verification_states=["VERIFIED"]

    )

    assert result.status == "RECORDED"

    assert not result.recovery_required


def test_uncertain_record():

    result = assess(

        60,

        session_states=["FINALIZED"],

        verification_states=["UNCERTAIN"]

    )

    assert result.status == "UNCERTAIN"


def test_conflicted_record():

    result = assess(

        60,

        verification_states=["CONFLICTED"]

    )

    assert result.status == "UNCERTAIN"


def test_completed_future_task():

    result = assess(
        -10,
        task_completed=True
    )

    assert result.status == "NO_LONGER_REQUIRED"

    assert result.recovery_required


def test_completed_past_task():

    result = assess(
        60,
        task_completed=True
    )

    assert result.status == "NO_LONGER_REQUIRED"

    assert not result.recovery_required


def test_deleted_future_task():

    result = assess(
        -10,
        task_deleted=True
    )

    assert result.status == "NO_LONGER_REQUIRED"

    assert result.recovery_required


def test_deleted_past_task():

    result = assess(
        60,
        task_deleted=True
    )

    assert not result.recovery_required


def test_finalized_without_work_log():

    result = assess(
        60,
        session_states=["FINALIZED"]
    )

    assert result.status == "REVIEW_REQUIRED"


def test_verified_early_study():

    result = assess(

        -10,

        session_states=["FINALIZED"],

        verification_states=["VERIFIED"]

    )

    assert result.status == "RECORDED"


def test_active_timer_takes_precedence():

    result = assess(

        60,

        session_states=["STARTED", "FINALIZED"],

        verification_states=["VERIFIED"]

    )

    assert result.status == "IN_PROGRESS"


def test_uncertain_record_takes_precedence():

    result = assess(

        60,

        verification_states=[
            "VERIFIED",
            "UNCERTAIN"
        ]

    )

    assert result.status == "UNCERTAIN"


def test_invalid_schedule_duration():

    with pytest.raises(ValueError):

        MissedSessionDetector.assess(
            END,
            START,
            START
        )


def test_timezone_normalization():

    result = MissedSessionDetector.assess(

        START.replace(tzinfo=timezone.utc),

        END.replace(tzinfo=timezone.utc),

        END

    )

    assert result.status == "MISSED"


def test_repeated_assessment_is_consistent():

    assert assess(60) == assess(60)
