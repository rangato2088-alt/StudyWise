
import pytest

from test_study_progress_service import (
    app,
    students,
    tasks,
    timer_environment,
    environment,
    stopped_session,
    confirm,
    task_details
)

from test_study_timer_service import (
    start,
    advance,
    apply
)

from app.extensions import db

from app.services.work_log_correction_service import (
    correct_work_log
)

from app.services.study_history_service import (
    get_study_history,
    get_work_log_revision_history
)

from app.services.schedule_persistence_service import (
    execute
)

from app.services import work_log_correction_service


def create_log(env, remaining=30):

    session_id = stopped_session(env)

    result = confirm(
        env,
        session_id,
        "PARTIAL",
        remaining=remaining
    )

    return result["work_log_id"]


def correct(env, log_id, **kwargs):

    defaults = {

        "outcome": "PARTIAL",

        "remaining_minutes": 15,

        "change_note": "Corrected workload estimate."

    }

    defaults.update(kwargs)

    return correct_work_log(

        env["user_id"],

        log_id,

        **defaults

    )


def revisions(env, log_id):

    return get_work_log_revision_history(
        env["user_id"],
        log_id
    )


def test_correct_remaining_workload(environment):

    log_id = create_log(environment)

    result = correct(
        environment,
        log_id
    )

    assert result["remaining_focus_minutes"] == 15

    assert task_details(environment)[
        "remaining_focus_minutes"
    ] == 15


def test_previous_workload_archived(environment):

    log_id = create_log(environment)

    correct(environment, log_id)

    history = revisions(
        environment,
        log_id
    )

    assert len(history) == 1

    assert history[0]["revision_number"] == 1

    assert history[0][
        "remaining_work_minutes_after"
    ] == 30


def test_actual_study_time_unchanged(environment):

    log_id = create_log(environment)

    result = correct(
        environment,
        log_id
    )

    assert result["actual_study_minutes"] == 25

    records = get_study_history(
        environment["user_id"]
    )

    assert records[0]["actual_study_minutes"] == 25


def test_actual_break_time_unchanged(environment):

    session_id = start(environment)

    advance(environment, 25)

    apply(
        environment,
        session_id,
        "START_BREAK"
    )

    advance(environment, 5)

    apply(
        environment,
        session_id,
        "STOP"
    )

    result = confirm(
        environment,
        session_id,
        "PARTIAL",
        remaining=30
    )

    corrected = correct(
        environment,
        result["work_log_id"]
    )

    assert corrected["actual_break_minutes"] == 5


def test_correct_to_completed(environment):

    log_id = create_log(environment)

    correct(
        environment,
        log_id,
        outcome="COMPLETED",
        remaining_minutes=None
    )

    task = task_details(environment)

    assert task["remaining_focus_minutes"] == 0

    assert task["progress_state"] == "COMPLETED"

    assert task["completed_at_utc"] is not None


def test_multiple_revisions(environment):

    log_id = create_log(environment)

    correct(environment, log_id)

    correct(
        environment,
        log_id,
        remaining_minutes=10
    )

    history = revisions(
        environment,
        log_id
    )

    assert [
        item["revision_number"]
        for item in history
    ] == [2, 1]

    assert [
        item["remaining_work_minutes_after"]
        for item in history
    ] == [15, 30]


def test_correction_reason_saved(environment):

    log_id = create_log(environment)

    correct(
        environment,
        log_id,
        change_note="Assignment requirements clarified."
    )

    assert revisions(environment, log_id)[0][
        "change_note"
    ] == "Assignment requirements clarified."


def test_missing_correction_reason(environment):

    log_id = create_log(environment)

    with pytest.raises(ValueError):

        correct(
            environment,
            log_id,
            change_note=""
        )


def test_invalid_remaining_workload(environment):

    log_id = create_log(environment)

    with pytest.raises(ValueError):

        correct(
            environment,
            log_id,
            remaining_minutes=-10
        )


def test_no_change_rejected(environment):

    log_id = create_log(environment)

    with pytest.raises(
        ValueError,
        match="No correction"
    ):

        correct(
            environment,
            log_id,
            remaining_minutes=30
        )


def test_foreign_student_rejected(environment):

    log_id = create_log(environment)

    with pytest.raises(ValueError):

        correct_work_log(
            environment["foreign_user_id"],
            log_id,
            "PARTIAL",
            remaining_minutes=10,
            change_note="Unauthorized correction."
        )


def test_stale_revision_rejected(environment):

    log_id = create_log(environment)

    correct(
        environment,
        log_id,
        expected_revision=0
    )

    with pytest.raises(
        ValueError,
        match="recently corrected"
    ):

        correct(
            environment,
            log_id,
            remaining_minutes=10,
            expected_revision=0
        )


def test_active_timer_blocks_correction(environment):

    log_id = create_log(environment)

    start(environment)

    with pytest.raises(
        ValueError,
        match="active timer"
    ):

        correct(environment, log_id)


def test_newer_session_blocks_correction(environment):

    log_id = create_log(environment)

    stopped_session(environment)

    with pytest.raises(
        ValueError,
        match="newer study session"
    ):

        correct(environment, log_id)


def test_uncertain_log_cannot_be_verified_by_correction(
    environment
):

    session_id = start(environment)

    advance(environment, 480)

    apply(
        environment,
        session_id,
        "STOP"
    )

    result = confirm(
        environment,
        session_id,
        "UNKNOWN"
    )

    with pytest.raises(
        ValueError,
        match="separate reconciliation"
    ):

        correct(
            environment,
            result["work_log_id"]
        )


def test_external_workload_change_blocks_correction(
    environment
):

    log_id = create_log(environment)

    execute("""
        UPDATE executable_tasks
        SET remaining_focus_minutes = 40
        WHERE task_id = :task_id
    """, {
        "task_id": environment["task_id"]
    })

    db.session.commit()

    with pytest.raises(
        ValueError,
        match="workload has changed"
    ):

        correct(environment, log_id)


def test_note_only_correction(environment):

    log_id = create_log(environment)

    result = correct(

        environment,

        log_id,

        remaining_minutes=30,

        student_note="Corrected study notes."

    )

    assert not result["progress_changed"]

    assert len(
        revisions(environment, log_id)
    ) == 1


def test_correction_rollback(
    environment,
    monkeypatch
):

    log_id = create_log(environment)

    def fail(*args, **kwargs):

        raise RuntimeError(
            "Simulated planning update failure."
        )

    monkeypatch.setattr(

        work_log_correction_service,

        "increment_planning_revisions",

        fail

    )

    with pytest.raises(RuntimeError):

        correct(environment, log_id)

    assert task_details(environment)[
        "remaining_focus_minutes"
    ] == 30

    assert revisions(
        environment,
        log_id
    ) == []

    records = get_study_history(
        environment["user_id"]
    )

    assert records[0][
        "remaining_work_minutes_after"
    ] == 30
