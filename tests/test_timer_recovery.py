
from datetime import datetime, timedelta

import pytest

from app.algorithms.study_timer import TimerEvent

from app.algorithms.timer_recovery import TimerRecovery


NOW = datetime(2026, 11, 28, 8, 0)


def event(kind, minutes):

    return TimerEvent(
        kind,
        NOW + timedelta(minutes=minutes)
    )


def evaluate(events, minutes):

    return TimerRecovery.evaluate(
        events,
        now=NOW + timedelta(minutes=minutes)
    )


def test_empty_timer():

    result = evaluate([], 0)

    assert not result.requires_review


def test_normal_study_session():

    result = evaluate([
        event("START", 0)
    ], 25)

    assert not result.requires_review

    assert result.current_state_seconds == 1500


def test_long_running_timer():

    result = evaluate([
        event("START", 0)
    ], 480)

    assert result.requires_review


def test_exact_study_threshold():

    result = evaluate([
        event("START", 0)
    ], 240)

    assert result.requires_review


def test_below_study_threshold():

    result = evaluate([
        event("START", 0)
    ], 239)

    assert not result.requires_review


def test_abandoned_pause():

    result = evaluate([
        event("START", 0),
        event("PAUSE", 25)
    ], 145)

    assert result.requires_review

    assert result.timer_state == "PAUSED"


def test_abandoned_break():

    result = evaluate([
        event("START", 0),
        event("START_BREAK", 25)
    ], 145)

    assert result.requires_review


def test_normal_break():

    result = evaluate([
        event("START", 0),
        event("START_BREAK", 25)
    ], 30)

    assert not result.requires_review


def test_normal_pause():

    result = evaluate([
        event("START", 0),
        event("PAUSE", 25)
    ], 35)

    assert not result.requires_review


def test_stopping_does_not_clear_warning():

    result = evaluate([
        event("START", 0),
        event("STOP", 480)
    ], 500)

    assert result.requires_review

    assert result.timer_state == "STOPPED"


def test_resuming_does_not_clear_warning():

    result = evaluate([
        event("START", 0),
        event("PAUSE", 25),
        event("RESUME", 200)
    ], 210)

    assert result.requires_review


def test_break_does_not_clear_warning():

    result = evaluate([
        event("START", 0),
        event("START_BREAK", 300),
        event("END_BREAK", 305)
    ], 310)

    assert result.requires_review


def test_normal_stopped_session():

    result = evaluate([
        event("START", 0),
        event("STOP", 25)
    ], 1000)

    assert not result.requires_review


def test_no_daily_study_limit():

    events = [
        event("START", 0)
    ]

    cursor = 0

    for _ in range(20):

        cursor += 25

        events.append(
            event("START_BREAK", cursor)
        )

        cursor += 5

        events.append(
            event("END_BREAK", cursor)
        )

    events.append(
        event("STOP", cursor + 25)
    )

    result = evaluate(
        events,
        cursor + 25
    )

    assert not result.requires_review


def test_future_event_rejected():

    with pytest.raises(ValueError):

        evaluate([
            event("START", 100)
        ], 50)


def test_multiple_recovery_reasons():

    result = evaluate([
        event("START", 0),
        event("PAUSE", 300),
        event("RESUME", 450)
    ], 460)

    assert result.requires_review

    assert len(result.reasons) == 2
