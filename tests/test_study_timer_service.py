
from datetime import timedelta
from uuid import uuid4

import pytest

from test_dependency_service import (
    app,
    students,
    tasks
)

from app.extensions import db

from app.services import study_timer_service as timer

from app.services.schedule_persistence_service import (
    execute,
    utc_now
)


# ========================================
# TEMPORARY TEST ENVIRONMENT
# ========================================

@pytest.fixture
def environment(
    students,
    tasks,
    monkeypatch
):

    user_id = students[0]

    foreign_user_id = students[1]

    task_id = tasks[0][1]

    clock = [utc_now()]

    monkeypatch.setattr(
        timer,
        "utc_now",
        lambda: clock[0]
    )

    data = {
        "user_id": user_id,
        "foreign_user_id": foreign_user_id,
        "task_id": task_id,
        "clock": clock
    }

    try:

        yield data

    finally:

        db.session.rollback()

        params = {"user_id": user_id}

        execute("""
            DELETE te
            FROM timer_events te
            JOIN work_sessions ws
                ON ws.session_id = te.session_id
            JOIN executable_tasks et
                ON et.task_id = ws.task_id
            JOIN main_tasks mt
                ON mt.main_task_id = et.main_task_id
            WHERE mt.user_id = :user_id
        """, params)

        execute("""
            DELETE ws
            FROM work_sessions ws
            JOIN executable_tasks et
                ON et.task_id = ws.task_id
            JOIN main_tasks mt
                ON mt.main_task_id = et.main_task_id
            WHERE mt.user_id = :user_id
        """, params)

        db.session.commit()


# ========================================
# TEST HELPERS
# ========================================

def start(env, event_uuid=None):

    return timer.start_study_session(
        env["user_id"],
        env["task_id"],
        event_uuid=event_uuid
    )


def advance(env, minutes):

    env["clock"][0] += timedelta(
        minutes=minutes
    )


def apply(
    env,
    session_id,
    kind,
    event_uuid=None
):

    return timer.apply_timer_event(
        env["user_id"],
        session_id,
        kind,
        event_uuid=event_uuid
    )


def status(env, session_id):

    return timer.get_study_timer(
        env["user_id"],
        session_id
    )


# ========================================
# SESSION CREATION
# ========================================

def test_start_session(environment):

    session_id = start(environment)

    result = status(
        environment,
        session_id
    )

    assert result["timer_state"] == "STUDYING"

    assert result["session_state"] == "STARTED"

    assert result["event_count"] == 1


def test_start_event_persisted(environment):

    session_id = start(environment)

    events = timer.load_timer_events(
        session_id
    )

    assert len(events) == 1

    assert events[0].kind == "START"


def test_active_timer_lookup(environment):

    session_id = start(environment)

    active = timer.get_active_session(
        environment["user_id"]
    )

    assert active["session_id"] == session_id


def test_second_active_timer_rejected(environment):

    start(environment)

    with pytest.raises(
        ValueError,
        match="already active"
    ):

        start(environment)


def test_duplicate_start_request(environment):

    event_uuid = str(uuid4())

    first = start(
        environment,
        event_uuid
    )

    second = start(
        environment,
        event_uuid
    )

    assert first == second

    assert status(
        environment,
        first
    )["event_count"] == 1


# ========================================
# TIMER STATES AND TIME CALCULATION
# ========================================

def test_running_timer(environment):

    session_id = start(environment)

    advance(environment, 25)

    result = status(
        environment,
        session_id
    )

    assert result["study_minutes"] == 25


def test_pause_timer(environment):

    session_id = start(environment)

    advance(environment, 20)

    result = apply(
        environment,
        session_id,
        "PAUSE"
    )

    assert result["timer_state"] == "PAUSED"

    assert result["session_state"] == "PAUSED"

    assert result["study_minutes"] == 20


def test_resume_timer(environment):

    session_id = start(environment)

    advance(environment, 15)

    apply(
        environment,
        session_id,
        "PAUSE"
    )

    advance(environment, 10)

    apply(
        environment,
        session_id,
        "RESUME"
    )

    advance(environment, 10)

    result = status(
        environment,
        session_id
    )

    assert result["timer_state"] == "STUDYING"

    assert result["study_minutes"] == 25

    assert result["paused_minutes"] == 10


def test_start_break(environment):

    session_id = start(environment)

    advance(environment, 25)

    result = apply(
        environment,
        session_id,
        "START_BREAK"
    )

    assert result["timer_state"] == "ON_BREAK"

    assert result["study_minutes"] == 25


def test_end_break(environment):

    session_id = start(environment)

    advance(environment, 25)

    apply(
        environment,
        session_id,
        "START_BREAK"
    )

    advance(environment, 5)

    result = apply(
        environment,
        session_id,
        "END_BREAK"
    )

    assert result["timer_state"] == "STUDYING"

    assert result["break_minutes"] == 5


def test_stop_requires_review(environment):

    session_id = start(environment)

    advance(environment, 25)

    result = apply(
        environment,
        session_id,
        "STOP"
    )

    assert result["timer_state"] == "STOPPED"

    assert result["session_state"] == "REVIEW_REQUIRED"

    assert result["needs_review"]

    assert result["closed_at_utc"] is not None


def test_stopped_timer_does_not_accumulate_time(
    environment
):

    session_id = start(environment)

    advance(environment, 25)

    apply(
        environment,
        session_id,
        "STOP"
    )

    advance(environment, 60)

    result = status(
        environment,
        session_id
    )

    assert result["study_minutes"] == 25


def test_stop_releases_active_timer(environment):

    session_id = start(environment)

    apply(
        environment,
        session_id,
        "STOP"
    )

    assert timer.get_active_session(
        environment["user_id"]
    ) is None


def test_timer_restored_from_database(environment):

    session_id = start(environment)

    advance(environment, 25)

    apply(
        environment,
        session_id,
        "START_BREAK"
    )

    advance(environment, 5)

    db.session.remove()

    result = status(
        environment,
        session_id
    )

    assert result["timer_state"] == "ON_BREAK"

    assert result["study_minutes"] == 25

    assert result["break_minutes"] == 5


# ========================================
# EVENT PROTECTION
# ========================================

def test_invalid_transition_rejected(environment):

    session_id = start(environment)

    with pytest.raises(ValueError):

        apply(
            environment,
            session_id,
            "RESUME"
        )

    assert status(
        environment,
        session_id
    )["event_count"] == 1


def test_duplicate_event_not_saved_twice(environment):

    session_id = start(environment)

    event_uuid = str(uuid4())

    advance(environment, 20)

    apply(
        environment,
        session_id,
        "PAUSE",
        event_uuid
    )

    apply(
        environment,
        session_id,
        "PAUSE",
        event_uuid
    )

    assert status(
        environment,
        session_id
    )["event_count"] == 2


def test_conflicting_event_uuid_rejected(environment):

    session_id = start(environment)

    event_uuid = str(uuid4())

    apply(
        environment,
        session_id,
        "PAUSE",
        event_uuid
    )

    with pytest.raises(
        ValueError,
        match="Conflicting"
    ):

        apply(
            environment,
            session_id,
            "RESUME",
            event_uuid
        )


def test_invalid_event_uuid_rejected(environment):

    with pytest.raises(ValueError):

        start(
            environment,
            event_uuid="invalid-uuid"
        )


def test_stopped_session_cannot_resume(environment):

    session_id = start(environment)

    apply(
        environment,
        session_id,
        "STOP"
    )

    with pytest.raises(ValueError):

        apply(
            environment,
            session_id,
            "RESUME"
        )


# ========================================
# OWNERSHIP AND SECURITY
# ========================================

def test_foreign_student_cannot_start_task(environment):

    with pytest.raises(ValueError):

        timer.start_study_session(
            environment["foreign_user_id"],
            environment["task_id"]
        )


def test_foreign_student_cannot_view_timer(environment):

    session_id = start(environment)

    result = timer.get_study_timer(
        environment["foreign_user_id"],
        session_id
    )

    assert result is None


def test_foreign_student_cannot_control_timer(
    environment
):

    session_id = start(environment)

    with pytest.raises(ValueError):

        timer.apply_timer_event(
            environment["foreign_user_id"],
            session_id,
            "STOP"
        )

    assert status(
        environment,
        session_id
    )["timer_state"] == "STUDYING"


def test_invalid_calendar_block_rejected(environment):

    with pytest.raises(
        ValueError,
        match="Invalid approved study block"
    ):

        timer.start_study_session(
            environment["user_id"],
            environment["task_id"],
            approved_block_id=0
        )


# ========================================
# ACADEMIC PROGRESS PROTECTION
# ========================================

def test_timer_does_not_change_task_progress(
    environment
):

    params = {
        "task_id": environment["task_id"]
    }

    before = dict(
        execute("""
            SELECT
                progress_state,
                remaining_focus_minutes
            FROM executable_tasks
            WHERE task_id = :task_id
        """, params).mappings().one()
    )

    session_id = start(environment)

    advance(environment, 25)

    apply(
        environment,
        session_id,
        "STOP"
    )

    after = dict(
        execute("""
            SELECT
                progress_state,
                remaining_focus_minutes
            FROM executable_tasks
            WHERE task_id = :task_id
        """, params).mappings().one()
    )

    assert before == after


# ========================================
# TRANSACTION ROLLBACK
# ========================================

def test_start_failure_rolls_back(
    environment,
    monkeypatch
):

    def simulated_failure(*args, **kwargs):

        raise RuntimeError(
            "Simulated timer event failure."
        )

    monkeypatch.setattr(
        timer,
        "save_timer_event",
        simulated_failure
    )

    with pytest.raises(RuntimeError):

        start(environment)

    assert timer.get_active_session(
        environment["user_id"]
    ) is None


def test_event_failure_rolls_back(
    environment,
    monkeypatch
):

    session_id = start(environment)

    original = timer.save_timer_event

    def simulated_failure(*args, **kwargs):

        original(*args, **kwargs)

        raise RuntimeError(
            "Simulated event persistence failure."
        )

    monkeypatch.setattr(
        timer,
        "save_timer_event",
        simulated_failure
    )

    with pytest.raises(RuntimeError):

        apply(
            environment,
            session_id,
            "PAUSE"
        )

    result = status(
        environment,
        session_id
    )

    assert result["event_count"] == 1

    assert result["timer_state"] == "STUDYING"
