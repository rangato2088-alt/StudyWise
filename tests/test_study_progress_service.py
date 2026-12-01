
import pytest

from test_study_timer_service import (
    app,
    students,
    tasks,
    environment as timer_environment,
    start,
    advance,
    apply
)

from app.extensions import db

from app.services import study_progress_service as progress

from app.services.schedule_persistence_service import (
    execute
)


@pytest.fixture
def environment(timer_environment, monkeypatch):

    env = timer_environment

    monkeypatch.setattr(
        progress,
        "utc_now",
        lambda: env["clock"][0]
    )

    try:

        yield env

    finally:

        db.session.rollback()

        execute("""
            DELETE wr
            FROM work_log_revisions wr
            JOIN work_logs wl
                ON wl.work_log_id = wr.work_log_id
            JOIN work_sessions ws
                ON ws.session_id = wl.session_id
            WHERE ws.task_id = :task_id
        """, {
            "task_id": env["task_id"]
        })

        execute("""
            DELETE wl
            FROM work_logs wl
            JOIN work_sessions ws
                ON ws.session_id = wl.session_id
            WHERE ws.task_id = :task_id
        """, {
            "task_id": env["task_id"]
        })

        db.session.commit()


def task_details(env):

    return dict(
        execute("""
            SELECT
                remaining_focus_minutes,
                progress_state,
                completed_at_utc
            FROM executable_tasks
            WHERE task_id = :task_id
        """, {
            "task_id": env["task_id"]
        }).mappings().one()
    )


def stopped_session(env):

    session_id = start(env)

    advance(env, 25)

    apply(
        env,
        session_id,
        "STOP"
    )

    return session_id


def confirm(
    env,
    session_id,
    outcome,
    remaining=None,
    note=None
):

    return progress.confirm_study_progress(

        env["user_id"],

        session_id,

        outcome,

        remaining_minutes=remaining,

        student_note=note

    )


def test_review_available(environment):

    session_id = stopped_session(environment)

    review = progress.get_progress_review(
        environment["user_id"],
        session_id
    )

    assert review["can_confirm"]


def test_completed_task(environment):

    session_id = stopped_session(environment)

    result = confirm(
        environment,
        session_id,
        "COMPLETED"
    )

    task = task_details(environment)

    assert task["remaining_focus_minutes"] == 0

    assert task["progress_state"] == "COMPLETED"

    assert task["completed_at_utc"] is not None

    assert result["progress_changed"]


def test_partial_progress(environment):

    session_id = stopped_session(environment)

    result = confirm(
        environment,
        session_id,
        "PARTIAL",
        remaining=15
    )

    task = task_details(environment)

    assert task["remaining_focus_minutes"] == 15

    assert task["progress_state"] == "IN_PROGRESS"

    assert result["remaining_focus_minutes"] == 15


def test_remaining_estimate_can_increase(environment):

    before = task_details(environment)

    session_id = stopped_session(environment)

    remaining = (
        before["remaining_focus_minutes"] + 30
    )

    confirm(
        environment,
        session_id,
        "PARTIAL",
        remaining=remaining
    )

    assert task_details(environment)[
        "remaining_focus_minutes"
    ] == remaining


def test_not_completed_preserves_workload(environment):

    before = task_details(environment)

    session_id = stopped_session(environment)

    confirm(
        environment,
        session_id,
        "NOT_COMPLETED"
    )

    assert task_details(environment) == before


def test_unknown_preserves_workload(environment):

    before = task_details(environment)

    session_id = stopped_session(environment)

    result = confirm(
        environment,
        session_id,
        "UNKNOWN"
    )

    assert task_details(environment) == before

    assert result["verification_state"] == "UNCERTAIN"


def test_actual_time_comes_from_timer(environment):

    session_id = stopped_session(environment)

    result = confirm(
        environment,
        session_id,
        "PARTIAL",
        remaining=5
    )

    assert result["actual_study_minutes"] == 25


def test_session_finalized(environment):

    session_id = stopped_session(environment)

    confirm(
        environment,
        session_id,
        "PARTIAL",
        remaining=10
    )

    review = progress.get_progress_review(
        environment["user_id"],
        session_id
    )

    assert review["session_state"] == "FINALIZED"

    assert not review["can_confirm"]

    assert review["existing_log"] is not None


def test_duplicate_confirmation_rejected(environment):

    session_id = stopped_session(environment)

    confirm(
        environment,
        session_id,
        "PARTIAL",
        remaining=10
    )

    with pytest.raises(ValueError):

        confirm(
            environment,
            session_id,
            "PARTIAL",
            remaining=5
        )


def test_active_session_cannot_be_confirmed(environment):

    session_id = start(environment)

    with pytest.raises(ValueError):

        confirm(
            environment,
            session_id,
            "COMPLETED"
        )


@pytest.mark.parametrize(
    "remaining",
    [0, -5, None, 3.5, True]
)
def test_invalid_partial_workload(
    environment,
    remaining
):

    session_id = stopped_session(environment)

    with pytest.raises(ValueError):

        confirm(
            environment,
            session_id,
            "PARTIAL",
            remaining=remaining
        )


def test_completed_cannot_have_remaining_work(environment):

    session_id = stopped_session(environment)

    with pytest.raises(ValueError):

        confirm(
            environment,
            session_id,
            "COMPLETED",
            remaining=10
        )


def test_foreign_student_cannot_confirm(environment):

    session_id = stopped_session(environment)

    with pytest.raises(ValueError):

        progress.confirm_study_progress(

            environment["foreign_user_id"],

            session_id,

            "COMPLETED"

        )


def test_foreign_student_cannot_view_review(environment):

    session_id = stopped_session(environment)

    assert progress.get_progress_review(

        environment["foreign_user_id"],

        session_id

    ) is None


def test_student_note_saved(environment):

    session_id = stopped_session(environment)

    confirm(

        environment,

        session_id,

        "PARTIAL",

        remaining=15,

        note="Completed the first assignment section."

    )

    review = progress.get_progress_review(
        environment["user_id"],
        session_id
    )

    assert review["existing_log"]["student_note"] == (
        "Completed the first assignment section."
    )


def test_failed_confirmation_rolls_back(
    environment,
    monkeypatch
):

    before = task_details(environment)

    session_id = stopped_session(environment)

    def simulated_failure(*args, **kwargs):

        raise RuntimeError(
            "Simulated revision update failure."
        )

    monkeypatch.setattr(

        progress,

        "increment_planning_revisions",

        simulated_failure

    )

    with pytest.raises(RuntimeError):

        confirm(
            environment,
            session_id,
            "COMPLETED"
        )

    assert task_details(environment) == before

    review = progress.get_progress_review(
        environment["user_id"],
        session_id
    )

    assert review["existing_log"] is None

    assert review["session_state"] == "REVIEW_REQUIRED"
