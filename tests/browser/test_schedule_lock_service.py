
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
    lock_schedule_block,
    unlock_schedule_block,
    get_block_lock_status,
    get_locked_blocks,
    get_lock_history,
    change_block_lock
)

from app.services import schedule_lock_service


@pytest.fixture
def environment(browser_student):

    student = browser_student

    block = execute("""
        SELECT ab.*
        FROM approved_schedule_blocks ab
        JOIN approved_schedule_versions av
            ON av.version_id = ab.version_id
        WHERE av.period_id = :period_id
          AND av.superseded_at_utc IS NULL
          AND ab.block_kind = 'STUDY'
        ORDER BY ab.start_at_utc
        LIMIT 1
    """, {

        "period_id": student["period_id"]

    }).mappings().one()

    return {

        **student,

        "block_id": block["approved_block_id"],

        "block_start": block["start_at_utc"]

    }


def lock(env, note=None):

    return lock_schedule_block(

        env["user_id"],

        env["block_id"],

        note

    )


def unlock(env, note=None):

    return unlock_schedule_block(

        env["user_id"],

        env["block_id"],

        note

    )


def status(env):

    return get_block_lock_status(

        env["user_id"],

        env["block_id"]

    )


def history(env):

    return get_lock_history(

        env["user_id"],

        env["block_id"]

    )


def test_initially_unlocked(environment):

    assert not status(environment)["is_locked"]


def test_lock_future_session(environment):

    result = lock(environment)

    assert result["is_locked"]

    assert status(environment)["is_locked"]


def test_unlock_session(environment):

    lock(environment)

    result = unlock(environment)

    assert not result["is_locked"]

    assert not status(environment)["is_locked"]


def test_duplicate_lock_rejected(environment):

    lock(environment)

    with pytest.raises(
        ValueError,
        match="already locked"
    ):

        lock(environment)


def test_unlock_without_lock_rejected(environment):

    with pytest.raises(
        ValueError,
        match="not locked"
    ):

        unlock(environment)


def test_lock_unlock_lock_history(environment):

    lock(environment)

    unlock(environment)

    lock(environment)

    records = history(environment)

    assert len(records) == 3

    assert [
        item["event_kind"]
        for item in records
    ] == [
        "LOCK",
        "UNLOCK",
        "LOCK"
    ]


def test_note_preserved(environment):

    lock(
        environment,
        note="Important exam preparation."
    )

    assert history(environment)[0]["note"] == (
        "Important exam preparation."
    )


def test_invalid_note_rejected(environment):

    with pytest.raises(ValueError):

        lock(
            environment,
            note="x" * 501
        )


def test_invalid_action_rejected(environment):

    with pytest.raises(ValueError):

        change_block_lock(

            environment["user_id"],

            environment["block_id"],

            "DELETE"

        )


def test_foreign_student_cannot_lock(
    environment,
    students
):

    with pytest.raises(ValueError):

        lock_schedule_block(

            students[1],

            environment["block_id"]

        )


def test_foreign_student_cannot_unlock(
    environment,
    students
):

    lock(environment)

    with pytest.raises(ValueError):

        unlock_schedule_block(

            students[1],

            environment["block_id"]

        )


def test_foreign_student_cannot_read_history(
    environment,
    students
):

    with pytest.raises(ValueError):

        get_lock_history(

            students[1],

            environment["block_id"]

        )


def test_locked_blocks_retrieved(environment):

    lock(environment)

    records = get_locked_blocks(

        environment["user_id"],

        environment["period_id"]

    )

    assert len(records) == 1

    assert records[0]["approved_block_id"] == (
        environment["block_id"]
    )


def test_unlocked_blocks_excluded(environment):

    lock(environment)

    unlock(environment)

    records = get_locked_blocks(

        environment["user_id"],

        environment["period_id"]

    )

    assert records == []


def test_past_session_cannot_be_locked(
    environment,
    monkeypatch
):

    monkeypatch.setattr(

        schedule_lock_service,

        "utc_now",

        lambda: environment["block_start"]
                + timedelta(minutes=1)

    )

    with pytest.raises(
        ValueError,
        match="Past or started"
    ):

        lock(environment)


def test_session_at_start_cannot_be_locked(
    environment,
    monkeypatch
):

    monkeypatch.setattr(

        schedule_lock_service,

        "utc_now",

        lambda: environment["block_start"]

    )

    with pytest.raises(ValueError):

        lock(environment)


def test_closed_period_protected(environment):

    execute("""
        UPDATE planning_periods
        SET period_status = 'CLOSED'
        WHERE period_id = :period_id
    """, {

        "period_id": environment["period_id"]

    })

    db.session.commit()

    with pytest.raises(
        ValueError,
        match="closed"
    ):

        lock(environment)


def test_lock_does_not_change_workload(environment):

    params = {

        "task_id": environment["task_id"]

    }

    before = execute("""
        SELECT remaining_focus_minutes
        FROM executable_tasks
        WHERE task_id = :task_id
    """, params).scalar_one()

    lock(environment)

    after = execute("""
        SELECT remaining_focus_minutes
        FROM executable_tasks
        WHERE task_id = :task_id
    """, params).scalar_one()

    assert before == after


def test_foreign_locked_blocks_not_exposed(
    environment,
    students
):

    lock(environment)

    result = get_locked_blocks(

        students[1],

        environment["period_id"]

    )

    assert result == []


def test_failed_action_preserves_history(environment):

    lock(environment)

    with pytest.raises(ValueError):

        lock(environment)

    assert len(history(environment)) == 1

    assert status(environment)["is_locked"]


def test_lock_does_not_change_calendar_time(environment):

    params = {

        "block_id": environment["block_id"]

    }

    query = """
        SELECT start_at_utc, end_at_utc
        FROM approved_schedule_blocks
        WHERE approved_block_id = :block_id
    """

    before = tuple(
        execute(query, params).one()
    )

    lock(environment)

    after = tuple(
        execute(query, params).one()
    )

    assert before == after


def test_completed_task_cannot_be_locked(environment):

    execute("""
        UPDATE executable_tasks
        SET remaining_focus_minutes = 0,
            progress_state = 'COMPLETED',
            completed_at_utc = UTC_TIMESTAMP(3)
        WHERE task_id = :task_id
    """, {

        "task_id": environment["task_id"]

    })

    db.session.commit()

    with pytest.raises(
        ValueError,
        match="no longer requires"
    ):

        lock(environment)
