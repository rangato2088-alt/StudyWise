
import pytest

from test_recovery_persistence_service import (
    app,
    students,
    browser_student,
    generate,
    proposal,
    active_version,
    count_ledger_events
)

from test_recovery_orchestration_service import (
    mark_changed,
    get_blocks
)

from app.extensions import db

from app.services import recovery_approval_service as recovery

from app.services.schedule_persistence_service import (
    execute
)

from app.services.schedule_lock_service import (
    lock_schedule_block,
    get_locked_blocks
)

from app.services.schedule_approval_service import (
    get_schedule_version_history,
    reject_schedule_proposal
)


def approve(student, proposal_id):

    return recovery.approve_recovery_proposal(

        student["user_id"],

        proposal_id

    )


def get_events(student):

    return execute("""
        SELECT le.*
        FROM capacity_ledger_events le
        JOIN capacity_segments cs
            ON cs.capacity_segment_id =
               le.capacity_segment_id
        WHERE cs.period_id = :period_id
        ORDER BY le.ledger_event_id
    """, {

        "period_id": student["period_id"]

    }).mappings().all()


def outstanding_minutes(student):

    return sum(

        event["affected_minutes"]

        if event["event_kind"] == "RESERVED"

        else -event["affected_minutes"]

        for event in get_events(student)

        if event["event_kind"] in (
            "RESERVED",
            "RELEASED"
        )

    )


def test_recovery_approval_creates_new_version(
    browser_student
):

    old_version = active_version(browser_student)

    proposal_id = generate(browser_student)

    version_id = approve(
        browser_student,
        proposal_id
    )

    assert version_id != old_version

    assert active_version(
        browser_student
    ) == version_id


def test_recovery_proposal_marked_approved(
    browser_student
):

    proposal_id = generate(browser_student)

    approve(browser_student, proposal_id)

    assert proposal(

        browser_student,

        proposal_id

    )["proposal_status"] == "APPROVED"


def test_old_version_superseded(browser_student):

    approve(

        browser_student,

        generate(browser_student)

    )

    history = get_schedule_version_history(

        browser_student["user_id"],

        browser_student["period_id"]

    )

    assert len(history) == 2

    assert history[0]["version_number"] == 2

    assert history[0]["superseded_at_utc"] is None

    assert history[1]["superseded_at_utc"] is not None


def test_old_calendar_blocks_preserved(
    browser_student
):

    before = get_blocks(browser_student)

    approve(

        browser_student,

        generate(browser_student)

    )

    after = get_blocks(browser_student)

    assert all(
        block in after
        for block in before
    )


def test_old_reservations_released(
    browser_student
):

    approve(

        browser_student,

        generate(browser_student)

    )

    released = [

        event

        for event in get_events(browser_student)

        if event["event_kind"] == "RELEASED"

    ]

    assert sum(

        event["affected_minutes"]

        for event in released

    ) == 70


def test_retained_capacity_not_counted_twice(
    browser_student
):

    before = outstanding_minutes(
        browser_student
    )

    approve(

        browser_student,

        generate(browser_student)

    )

    assert outstanding_minutes(
        browser_student
    ) == before == 70


def test_new_version_has_reservations(
    browser_student
):

    version_id = approve(

        browser_student,

        generate(browser_student)

    )

    records = execute("""
        SELECT le.*
        FROM capacity_ledger_events le
        JOIN approved_schedule_blocks ab
            ON ab.approved_block_id =
               le.approved_block_id
        WHERE ab.version_id = :version_id
          AND le.event_kind = 'RESERVED'
    """, {

        "version_id": version_id

    }).mappings().all()

    assert records

    assert sum(

        row["affected_minutes"]

        for row in records

    ) == 70


def test_student_lock_transferred(
    browser_student
):

    block = next(

        block

        for block in get_blocks(browser_student)

        if block["block_kind"] == "STUDY"

    )

    lock_schedule_block(

        browser_student["user_id"],

        block["approved_block_id"],

        note="Important study session"

    )

    version_id = approve(

        browser_student,

        generate(browser_student)

    )

    locked = get_locked_blocks(

        browser_student["user_id"],

        browser_student["period_id"]

    )

    assert len(locked) == 1

    assert locked[0]["version_id"] == version_id

    assert locked[0]["start_at_utc"] == (
        block["start_at_utc"]
    )

    assert locked[0]["end_at_utc"] == (
        block["end_at_utc"]
    )

    assert locked[0]["task_id"] == block["task_id"]

    assert locked[0]["lock_note"] == (
        "Important study session"
    )


def test_duplicate_approval_rejected(
    browser_student
):

    proposal_id = generate(browser_student)

    approve(browser_student, proposal_id)

    before = count_ledger_events(
        browser_student
    )

    with pytest.raises(ValueError):

        approve(browser_student, proposal_id)

    assert count_ledger_events(
        browser_student
    ) == before


def test_outdated_proposal_rejected(
    browser_student
):

    proposal_id = generate(browser_student)

    mark_changed(browser_student)

    with pytest.raises(ValueError):

        approve(browser_student, proposal_id)


def test_rejected_proposal_cannot_be_approved(
    browser_student
):

    proposal_id = generate(browser_student)

    reject_schedule_proposal(

        browser_student["user_id"],

        proposal_id

    )

    with pytest.raises(ValueError):

        approve(browser_student, proposal_id)


def test_foreign_student_cannot_approve(
    browser_student,
    students
):

    proposal_id = generate(browser_student)

    with pytest.raises(ValueError):

        recovery.approve_recovery_proposal(

            students[1],

            proposal_id

        )


def test_initial_proposal_rejected(
    browser_student
):

    proposal_id = execute("""
        SELECT approved_proposal_id
        FROM approved_schedule_versions
        WHERE period_id = :period_id
          AND version_number = 1
    """, {

        "period_id": browser_student["period_id"]

    }).scalar_one()

    with pytest.raises(ValueError):

        approve(browser_student, proposal_id)


def test_second_recovery_approval(
    browser_student
):

    first = approve(

        browser_student,

        generate(browser_student)

    )

    second = approve(

        browser_student,

        generate(browser_student)

    )

    assert first != second

    history = get_schedule_version_history(

        browser_student["user_id"],

        browser_student["period_id"]

    )

    assert len(history) == 3

    assert history[0]["version_number"] == 3

    assert outstanding_minutes(
        browser_student
    ) == 70


def test_completed_task_recovery_approval(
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

    proposal_id = generate(browser_student)

    version_id = approve(
        browser_student,
        proposal_id
    )

    count = execute("""
        SELECT COUNT(*)
        FROM approved_schedule_blocks
        WHERE version_id = :version_id
          AND block_kind = 'STUDY'
    """, {

        "version_id": version_id

    }).scalar_one()

    assert count == 0

    assert outstanding_minutes(
        browser_student
    ) == 0


def test_failure_rolls_back_entire_approval(
    browser_student,
    monkeypatch
):

    proposal_id = generate(browser_student)

    old_version = active_version(browser_student)

    before_blocks = get_blocks(browser_student)

    before_events = get_events(browser_student)

    original = (
        recovery.record_approved_capacity_reservations
    )

    def fail(*args, **kwargs):

        original(*args, **kwargs)

        raise RuntimeError(
            "Simulated capacity reservation failure."
        )

    monkeypatch.setattr(

        recovery,

        "record_approved_capacity_reservations",

        fail

    )

    with pytest.raises(

        RuntimeError,

        match="Simulated capacity reservation failure"

    ):

        approve(browser_student, proposal_id)

    assert active_version(
        browser_student
    ) == old_version

    assert get_blocks(
        browser_student
    ) == before_blocks

    assert get_events(
        browser_student
    ) == before_events

    assert proposal(

        browser_student,

        proposal_id

    )["proposal_status"] == "READY"
