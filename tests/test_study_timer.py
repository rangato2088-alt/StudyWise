
from datetime import datetime, timedelta, timezone

import pytest

from app.algorithms.study_timer import (
    StudyTimer,
    TimerEvent
)


NOW = datetime(2026, 11, 28, 8, 0)


def event(kind, minute):

    return TimerEvent(
        kind,
        NOW + timedelta(minutes=minute)
    )


def calculate(events, minute=120):

    return StudyTimer.calculate(
        events,
        now=NOW + timedelta(minutes=minute)
    )


def test_empty_timer():

    result = calculate([])

    assert result.state == "NOT_STARTED"

    assert result.study_seconds == 0


def test_active_study_timer():

    result = calculate(
        [event("START", 0)],
        minute=25
    )

    assert result.state == "STUDYING"

    assert result.study_minutes == 25


def test_stopped_timer():

    result = calculate([
        event("START", 0),
        event("STOP", 25)
    ])

    assert result.state == "STOPPED"

    assert result.study_minutes == 25


def test_pause_excluded_from_study():

    result = calculate([
        event("START", 0),
        event("PAUSE", 15),
        event("RESUME", 25),
        event("STOP", 35)
    ])

    assert result.study_minutes == 25

    assert result.paused_minutes == 10


def test_break_excluded_from_study():

    result = calculate([
        event("START", 0),
        event("START_BREAK", 25),
        event("END_BREAK", 30),
        event("STOP", 55)
    ])

    assert result.study_minutes == 50

    assert result.break_minutes == 5


def test_skipped_break():

    result = calculate([
        event("START", 0),
        event("STOP", 50)
    ])

    assert result.study_minutes == 50

    assert result.break_minutes == 0


def test_multiple_state_transitions():

    result = calculate([
        event("START", 0),
        event("START_BREAK", 25),
        event("END_BREAK", 30),
        event("PAUSE", 45),
        event("RESUME", 55),
        event("STOP", 75)
    ])

    assert result.study_minutes == 60

    assert result.break_minutes == 5

    assert result.paused_minutes == 10


def test_stop_while_paused():

    result = calculate([
        event("START", 0),
        event("PAUSE", 25),
        event("STOP", 35)
    ])

    assert result.study_minutes == 25

    assert result.paused_minutes == 10

    assert result.state == "STOPPED"


def test_stop_during_break():

    result = calculate([
        event("START", 0),
        event("START_BREAK", 25),
        event("STOP", 28)
    ])

    assert result.study_minutes == 25

    assert result.break_minutes == 3


def test_active_break():

    result = calculate([
        event("START", 0),
        event("START_BREAK", 25)
    ], minute=30)

    assert result.state == "ON_BREAK"

    assert result.break_minutes == 5


def test_active_pause():

    result = calculate([
        event("START", 0),
        event("PAUSE", 25)
    ], minute=45)

    assert result.study_minutes == 25

    assert result.paused_minutes == 20


@pytest.mark.parametrize(
    "events",
    [
        [event("STOP", 0)],

        [event("PAUSE", 0)],

        [
            event("START", 0),
            event("START", 1)
        ],

        [
            event("START", 0),
            event("RESUME", 1)
        ],

        [
            event("START", 0),
            event("END_BREAK", 1)
        ],

        [
            event("START", 0),
            event("STOP", 1),
            event("RESUME", 2)
        ]
    ]
)
def test_invalid_transitions(events):

    with pytest.raises(
        ValueError,
        match="Invalid timer transition"
    ):

        calculate(events)


def test_out_of_order_events():

    with pytest.raises(
        ValueError,
        match="out of order"
    ):

        calculate([
            event("START", 10),
            event("STOP", 5)
        ])


def test_future_event():

    with pytest.raises(
        ValueError,
        match="future"
    ):

        calculate([
            event("START", 150)
        ])


def test_partial_minute_preserved():

    result = StudyTimer.calculate(
        [
            TimerEvent("START", NOW),

            TimerEvent(
                "STOP",
                NOW + timedelta(seconds=95)
            )
        ],
        now=NOW + timedelta(minutes=2)
    )

    assert result.study_seconds == 95

    assert result.study_minutes == 1


def test_timezone_normalization():

    aware_start = NOW.replace(
        tzinfo=timezone.utc
    )

    result = StudyTimer.calculate(
        [
            TimerEvent("START", aware_start),
            event("STOP", 25)
        ],
        now=NOW + timedelta(minutes=30)
    )

    assert result.study_minutes == 25


def test_timer_recovery_from_events():

    events = [
        event("START", 0),
        event("PAUSE", 20),
        event("RESUME", 30)
    ]

    first = calculate(events, minute=40)

    recovered = calculate(events, minute=50)

    assert first.study_minutes == 30

    assert recovered.study_minutes == 40

    assert recovered.paused_minutes == 10


def test_no_time_accumulation_after_stop():

    events = [
        event("START", 0),
        event("STOP", 25)
    ]

    first = calculate(events, minute=30)

    later = calculate(events, minute=120)

    assert first == later
