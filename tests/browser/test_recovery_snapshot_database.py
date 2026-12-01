
from datetime import timedelta

import pytest

from test_study_progress_browser import (
    app,
    students,
    browser_student
)

from app.extensions import db

from app.services.schedule_persistence_service import (
    execute
)

from app.services.schedule_lock_service import (
    lock_schedule_block
)

from app.services.recovery_snapshot_service import (
    get_recovery_snapshot
)


def snapshot(student, now=None):

    return get_recovery_snapshot(

        student["user_id"],

        student["period_id"],

        now=now

    )


def study_blocks(records):

    return [

        item

        for item in records

        if item["block"].kind == "STUDY"

    ]


def test_active_version_retrieved(browser_student):

    result = snapshot(browser_student)

    assert result["version_id"] > 0

    assert result["period_id"] == (
        browser_student["period_id"]
    )


def test_future_sessions_retrieved(browser_student):

    result = snapshot(browser_student)

    assert study_blocks(result["future"])

    assert result["historical"] == []


def test_future_sessions_retained(browser_student):

    result = snapshot(browser_student)

    assert study_blocks(result["retained"])


def test_initial_schedule_has_no_locks(browser_student):

    result = snapshot(browser_student)

    assert result["locked"] == []


def test_student_lock_identified(browser_student):

    result = snapshot(browser_student)

    item = study_blocks(
        result["future"]
    )[0]

    lock_schedule_block(

        browser_student["user_id"],

        item["approved_block_id"]

    )

    updated = snapshot(browser_student)

    assert len(updated["locked"]) == 1

    assert updated["locked"][0][
        "approved_block_id"
    ] == item["approved_block_id"]


def test_historical_sessions_excluded_from_retention(
    browser_student
):

    result = snapshot(browser_student)

    last_end = max(

        item["block"].end

        for item in result["future"]

    )

    updated = snapshot(

        browser_student,

        now=last_end + timedelta(minutes=1)

    )

    assert study_blocks(updated["historical"])

    assert updated["retained"] == []


def test_ongoing_calendar_window_detected(
    browser_student
):

    result = snapshot(browser_student)

    block = study_blocks(
        result["future"]
    )[0]["block"]

    updated = snapshot(

        browser_student,

        now=block.start + timedelta(minutes=1)

    )

    assert updated["ongoing"]

    assert "CURRENT_CALENDAR_WINDOW" in (
        updated["blockers"]
    )

    assert not updated["can_generate_recovery"]


def test_completed_task_sessions_obsolete(
    browser_student
):

    execute("""
        UPDATE executable_tasks
        SET remaining_focus_minutes = 0,
            progress_state = 'COMPLETED',
            completed_at_utc = UTC_TIMESTAMP(3)
        WHERE task_id = :task_id
    """, {

        "task_id": browser_student["task_id"]

    })

    db.session.commit()

    result = snapshot(browser_student)

    assert study_blocks(result["obsolete"])

    assert not study_blocks(
        result["retained"]
    )


def test_obsolete_locked_session_requires_review(
    browser_student
):

    original = snapshot(browser_student)

    item = study_blocks(
        original["future"]
    )[0]

    lock_schedule_block(

        browser_student["user_id"],

        item["approved_block_id"]

    )

    execute("""
        UPDATE executable_tasks
        SET remaining_focus_minutes = 0,
            progress_state = 'COMPLETED',
            completed_at_utc = UTC_TIMESTAMP(3)
        WHERE task_id = :task_id
    """, {

        "task_id": browser_student["task_id"]

    })

    db.session.commit()

    result = snapshot(browser_student)

    assert result["conflicts"]

    assert "PROTECTED_BLOCK_CONFLICT" in (
        result["blockers"]
    )

    assert not result["can_generate_recovery"]


def test_changed_input_revision_detected(
    browser_student
):

    execute("""
        UPDATE planning_periods
        SET input_revision = input_revision + 1
        WHERE period_id = :period_id
    """, {

        "period_id": browser_student["period_id"]

    })

    db.session.commit()

    result = snapshot(browser_student)

    assert result["triggers"]["inputs_changed"]

    assert result["can_generate_recovery"]


def test_foreign_student_rejected(
    browser_student,
    students
):

    with pytest.raises(ValueError):

        get_recovery_snapshot(

            students[1],

            browser_student["period_id"]

        )


def test_closed_period_rejected(browser_student):

    execute("""
        UPDATE planning_periods
        SET period_status = 'CLOSED'
        WHERE period_id = :period_id
    """, {

        "period_id": browser_student["period_id"]

    })

    db.session.commit()

    with pytest.raises(

        ValueError,

        match="closed"

    ):

        snapshot(browser_student)


def test_snapshot_does_not_modify_calendar(
    browser_student
):

    query = """
        SELECT ab.*
        FROM approved_schedule_blocks ab
        JOIN approved_schedule_versions av
            ON av.version_id = ab.version_id
        WHERE av.period_id = :period_id
        ORDER BY ab.approved_block_id
    """

    params = {

        "period_id": browser_student["period_id"]

    }

    before = [

        dict(row)

        for row in execute(
            query, params
        ).mappings().all()

    ]

    snapshot(browser_student)

    after = [

        dict(row)

        for row in execute(
            query, params
        ).mappings().all()

    ]

    assert before == after


def test_snapshot_does_not_modify_workload(
    browser_student
):

    query = """
        SELECT remaining_focus_minutes
        FROM executable_tasks
        WHERE task_id = :task_id
    """

    params = {

        "task_id": browser_student["task_id"]

    }

    before = execute(
        query, params
    ).scalar_one()

    snapshot(browser_student)

    after = execute(
        query, params
    ).scalar_one()

    assert before == after


def test_snapshot_does_not_create_proposal(
    browser_student
):

    query = """
        SELECT COUNT(*)
        FROM schedule_proposals
        WHERE period_id = :period_id
    """

    params = {

        "period_id": browser_student["period_id"]

    }

    before = execute(
        query, params
    ).scalar()

    snapshot(browser_student)

    after = execute(
        query, params
    ).scalar()

    assert before == after
