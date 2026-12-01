
from datetime import timedelta

from test_study_progress_browser import (
    app,
    students,
    browser_student
)

from app.extensions import db

from app.services.schedule_persistence_service import (
    execute
)

from app.services.recovery_trigger_service import (
    get_recovery_triggers
)


def get_schedule_times(student):

    return execute("""
        SELECT
            MIN(ab.start_at_utc) AS first_start,
            MAX(ab.end_at_utc) AS last_end
        FROM approved_schedule_blocks ab
        JOIN approved_schedule_versions av
            ON av.version_id = ab.version_id
        WHERE av.period_id = :period_id
          AND av.superseded_at_utc IS NULL
          AND ab.block_kind = 'STUDY'
    """, {

        "period_id": student["period_id"]

    }).mappings().one()


def test_future_schedule_no_recovery(browser_student):

    student = browser_student

    times = get_schedule_times(student)

    result = get_recovery_triggers(

        student["user_id"],

        student["period_id"],

        now=times["first_start"] - timedelta(minutes=1)

    )

    assert not result["needs_recovery"]

    assert result["missed_session_count"] == 0


def test_missed_sessions_detected(browser_student):

    student = browser_student

    times = get_schedule_times(student)

    result = get_recovery_triggers(

        student["user_id"],

        student["period_id"],

        now=times["last_end"] + timedelta(minutes=1)

    )

    assert result["needs_recovery"]

    assert result["missed_session_count"] > 0

    assert "MISSED_SESSIONS" in result["recovery_reasons"]


def test_changed_inputs_trigger_recovery(browser_student):

    student = browser_student

    execute("""
        UPDATE planning_periods
        SET input_revision = input_revision + 1
        WHERE period_id = :period_id
    """, {
        "period_id": student["period_id"]
    })

    db.session.commit()

    times = get_schedule_times(student)

    result = get_recovery_triggers(

        student["user_id"],

        student["period_id"],

        now=times["first_start"] - timedelta(minutes=1)

    )

    assert result["inputs_changed"]

    assert result["needs_recovery"]

    assert "ACADEMIC_INPUTS_CHANGED" in (
        result["recovery_reasons"]
    )


def test_foreign_student_access_denied(
    browser_student,
    students
):

    result = get_recovery_triggers(

        students[1],

        browser_student["period_id"]

    )

    assert result is None


def test_detection_does_not_increase_workload(
    browser_student
):

    student = browser_student

    params = {
        "task_id": student["task_id"]
    }

    before = execute("""
        SELECT remaining_focus_minutes
        FROM executable_tasks
        WHERE task_id = :task_id
    """, params).scalar_one()

    times = get_schedule_times(student)

    get_recovery_triggers(

        student["user_id"],

        student["period_id"],

        now=times["last_end"] + timedelta(minutes=1)

    )

    after = execute("""
        SELECT remaining_focus_minutes
        FROM executable_tasks
        WHERE task_id = :task_id
    """, params).scalar_one()

    assert before == after
