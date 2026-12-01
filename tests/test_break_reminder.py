
from datetime import datetime, timedelta

import pytest

from app.algorithms.study_timer import TimerEvent

from app.algorithms.focus_capacity import StudyPattern

from app.algorithms.break_reminder import BreakReminder


NOW = datetime(2026, 11, 28, 8, 0)

PATTERN = StudyPattern(25, 5)


def event(kind, minute):

    return TimerEvent(
        kind,
        NOW + timedelta(minutes=minute)
    )


def calculate(events, minute, pattern=PATTERN):

    return BreakReminder.calculate(

        events,

        pattern,

        now=NOW + timedelta(minutes=minute)

    )


@pytest.mark.parametrize(
    "focus, rest",
    [(25, 5), (35, 10), (50, 10)]
)
def test_focus_reminder_all_styles(focus, rest):

    result = calculate(

        [event("START", 0)],

        focus,

        StudyPattern(focus, rest)

    )

    assert result.focus_reminder_due

    assert result.focus_remaining_seconds == 0


def test_no_early_reminder():

    result = calculate(
        [event("START", 0)],
        24
    )

    assert not result.focus_reminder_due

    assert result.focus_remaining_seconds == 60


def test_continue_studying_after_reminder():

    result = calculate(
        [event("START", 0)],
        40
    )

    assert result.focus_cycle_seconds == 2400

    assert result.current_break_seconds == 0


def test_pause_does_not_count_as_focus():

    result = calculate([
        event("START", 0),
        event("PAUSE", 20)
    ], 40)

    assert result.focus_cycle_seconds == 1200

    assert not result.focus_reminder_due


def test_resume_continues_focus_cycle():

    result = calculate([
        event("START", 0),
        event("PAUSE", 20),
        event("RESUME", 30)
    ], 35)

    assert result.focus_reminder_due


def test_break_countdown():

    result = calculate([
        event("START", 0),
        event("START_BREAK", 25)
    ], 27)

    assert result.current_break_seconds == 120

    assert result.break_remaining_seconds == 180

    assert not result.break_reminder_due


def test_break_complete():

    result = calculate([
        event("START", 0),
        event("START_BREAK", 25)
    ], 30)

    assert result.break_reminder_due

    assert result.break_remaining_seconds == 0


def test_extended_break_allowed():

    result = calculate([
        event("START", 0),
        event("START_BREAK", 25)
    ], 35)

    assert result.current_break_seconds == 600

    assert result.break_reminder_due


def test_second_break_is_independent():

    result = calculate([
        event("START", 0),
        event("START_BREAK", 25),
        event("END_BREAK", 30),
        event("START_BREAK", 55)
    ], 57)

    assert result.current_break_seconds == 120

    assert result.break_remaining_seconds == 180

    assert not result.break_reminder_due


def test_new_focus_cycle_after_break():

    result = calculate([
        event("START", 0),
        event("START_BREAK", 25),
        event("END_BREAK", 30)
    ], 40)

    assert result.focus_cycle_seconds == 600

    assert result.focus_remaining_seconds == 900

    assert not result.focus_reminder_due


def test_new_cycle_has_new_identifier():

    first = calculate([
        event("START", 0)
    ], 25)

    second = calculate([
        event("START", 0),
        event("START_BREAK", 25),
        event("END_BREAK", 30)
    ], 35)

    assert first.cycle_id != second.cycle_id


def test_stopped_session_has_no_reminder():

    result = calculate([
        event("START", 0),
        event("STOP", 30)
    ], 60)

    assert not result.focus_reminder_due

    assert not result.break_reminder_due


def test_no_study_style():

    result = calculate(
        [event("START", 0)],
        60,
        pattern=None
    )

    assert result.focus_remaining_seconds is None

    assert not result.focus_reminder_due


def test_refresh_during_break():

    events = [
        event("START", 0),
        event("START_BREAK", 25)
    ]

    first = calculate(events, 27)

    recovered = calculate(events, 29)

    assert first.current_break_seconds == 120

    assert recovered.current_break_seconds == 240
