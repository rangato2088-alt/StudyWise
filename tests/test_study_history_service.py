
import pytest

from test_study_progress_service import (
    app,
    students,
    tasks,
    timer_environment,
    environment,
    stopped_session,
    confirm
)

from test_study_timer_service import (
    start,
    advance,
    apply
)

from app.services.study_history_service import (
    get_study_history,
    calculate_study_statistics,
    get_study_history_dashboard,
    get_work_log_revision_history
)


def record(
    study,
    breaks=0,
    state="VERIFIED",
    outcome="PARTIAL",
    task_id=1
):

    return {
        "actual_study_minutes": study,
        "actual_break_minutes": breaks,
        "verification_state": state,
        "outcome": outcome,
        "task_id": task_id
    }


def test_empty_statistics():

    result = calculate_study_statistics([])

    assert result["verified_focus_minutes"] == 0
    assert result["total_sessions"] == 0
    assert result["average_focus_minutes"] == 0


def test_verified_focus_total():

    result = calculate_study_statistics([
        record(25),
        record(35)
    ])

    assert result["verified_focus_minutes"] == 60


def test_verified_break_total():

    result = calculate_study_statistics([
        record(25, 5),
        record(50, 10)
    ])

    assert result["verified_break_minutes"] == 15


def test_uncertain_focus_excluded():

    result = calculate_study_statistics([
        record(25),
        record(480, state="UNCERTAIN")
    ])

    assert result["verified_focus_minutes"] == 25
    assert result["uncertain_sessions"] == 1


def test_conflicted_focus_excluded():

    result = calculate_study_statistics([
        record(35),
        record(100, state="CONFLICTED")
    ])

    assert result["verified_focus_minutes"] == 35
    assert result["conflicted_sessions"] == 1


def test_unverified_breaks_excluded():

    result = calculate_study_statistics([
        record(25, 5),
        record(480, 60, state="UNCERTAIN")
    ])

    assert result["verified_break_minutes"] == 5


def test_average_verified_focus():

    result = calculate_study_statistics([
        record(25),
        record(35),
        record(480, state="UNCERTAIN")
    ])

    assert result["average_focus_minutes"] == 30


def test_completed_task_count():

    result = calculate_study_statistics([
        record(25, outcome="COMPLETED", task_id=1),
        record(35, outcome="COMPLETED", task_id=2)
    ])

    assert result["completed_task_count"] == 2


def test_uncertain_completion_excluded():

    result = calculate_study_statistics([
        record(
            25,
            state="UNCERTAIN",
            outcome="COMPLETED"
        )
    ])

    assert result["completed_task_count"] == 0


def test_duplicate_task_completion_counted_once():

    result = calculate_study_statistics([
        record(25, outcome="COMPLETED"),
        record(35, outcome="COMPLETED")
    ])

    assert result["completed_task_count"] == 1


def test_database_history(environment):

    session_id = stopped_session(environment)

    confirm(
        environment,
        session_id,
        "PARTIAL",
        remaining=30
    )

    records = get_study_history(
        environment["user_id"]
    )

    assert len(records) == 1

    assert records[0]["actual_study_minutes"] == 25


def test_database_statistics(environment):

    session_id = stopped_session(environment)

    confirm(
        environment,
        session_id,
        "PARTIAL",
        remaining=30
    )

    result = get_study_history_dashboard(
        environment["user_id"]
    )

    assert result["statistics"][
        "verified_focus_minutes"
    ] == 25


def test_database_uncertain_excluded(environment):

    session_id = start(environment)

    advance(environment, 480)

    apply(
        environment,
        session_id,
        "STOP"
    )

    confirm(
        environment,
        session_id,
        "UNKNOWN"
    )

    result = get_study_history_dashboard(
        environment["user_id"]
    )

    stats = result["statistics"]

    assert stats["verified_focus_minutes"] == 0
    assert stats["uncertain_sessions"] == 1


def test_pending_review_not_in_history(environment):

    stopped_session(environment)

    assert get_study_history(
        environment["user_id"]
    ) == []


def test_foreign_student_history(environment):

    session_id = stopped_session(environment)

    confirm(
        environment,
        session_id,
        "PARTIAL",
        remaining=30
    )

    assert get_study_history(
        environment["foreign_user_id"]
    ) == []


def test_empty_revision_history(environment):

    session_id = stopped_session(environment)

    result = confirm(
        environment,
        session_id,
        "PARTIAL",
        remaining=30
    )

    revisions = get_work_log_revision_history(
        environment["user_id"],
        result["work_log_id"]
    )

    assert revisions == []


def test_foreign_revision_access_denied(environment):

    session_id = stopped_session(environment)

    result = confirm(
        environment,
        session_id,
        "PARTIAL",
        remaining=30
    )

    revisions = get_work_log_revision_history(
        environment["foreign_user_id"],
        result["work_log_id"]
    )

    assert revisions is None
