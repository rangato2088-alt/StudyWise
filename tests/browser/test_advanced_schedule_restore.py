
import pytest

from test_schedule_restore_service import (
    app,
    students,
    browser_student,
    restore,
    generate,
    approve,
    proposal,
    active_version,
    get_events
)

from test_recovery_orchestration_service import (
    mark_changed
)

from test_mixed_reserve_recovery import (
    active_blocks,
    booked_minutes,
    ledger_balance,
    change_workload
)

from app.extensions import db

from app.services.schedule_persistence_service import (
    execute
)

from app.services.schedule_lock_service import (
    lock_schedule_block,
    get_locked_blocks
)

from app.services.schedule_restore_service import (
    load_restore_source
)

from app.services.schedule_approval_service import (
    get_schedule_version_history
)

from app.services import (
    recovery_approval_service as approval,
    recovery_persistence_service as persistence
)

from datetime import timedelta


# ========================================
# REUSABLE HELPERS
# ========================================

def block_keys(rows):

    return {
        (
            row["block_kind"],
            row["task_id"],
            row["start_at_utc"],
            row["end_at_utc"],
            row["original_capacity_kind"]
        )

        for row in rows

        if row["block_kind"] in ("STUDY", "BREAK")
    }


def version_blocks(version_id):

    return execute("""
        SELECT *
        FROM approved_schedule_blocks
        WHERE version_id = :version_id
        ORDER BY start_at_utc
    """, {
        "version_id": version_id
    }).mappings().all()


def create_changed_version(student):

    source = active_version(student)

    change_workload(student, 90)

    current = approve(
        student,
        generate(student)
    )

    assert block_keys(version_blocks(source)) != (
        block_keys(version_blocks(current))
    )

    return source, current


# ========================================
# DIFFERENT CALENDAR VERSIONS
# ========================================

def test_restore_from_different_calendar(
    browser_student
):

    source, current = create_changed_version(
        browser_student
    )

    proposal_id = restore(
        browser_student,
        source
    )

    result = proposal(
        browser_student,
        proposal_id
    )

    assert result["summary"]["restore_version_id"] == source

    assert result["summary"]["replaces_version_id"] == current

    assert result["summary"]["scheduled_focus_minutes"] == 90

    assert result["summary"]["restore_matched_blocks"] > 0


def test_restore_preserves_current_workload(
    browser_student
):

    source, _ = create_changed_version(
        browser_student
    )

    approve(
        browser_student,
        restore(browser_student, source)
    )

    remaining = execute("""
        SELECT remaining_focus_minutes
        FROM executable_tasks
        WHERE task_id = :task_id
    """, {
        "task_id": browser_student["task_id"]
    }).scalar_one()

    assert remaining == 90


def test_restore_preserves_original_versions(
    browser_student
):

    source, current = create_changed_version(
        browser_student
    )

    before_source = version_blocks(source)

    before_current = version_blocks(current)

    new_version = approve(
        browser_student,
        restore(browser_student, source)
    )

    assert new_version not in (source, current)

    assert version_blocks(source) == before_source

    assert version_blocks(current) == before_current


# ========================================
# CURRENT STUDENT LOCK PROTECTION
# ========================================

def test_restore_preserves_new_current_lock(
    browser_student
):

    source, current = create_changed_version(
        browser_student
    )

    source_keys = block_keys(
        version_blocks(source)
    )

    block = next(

        row

        for row in active_blocks(browser_student)

        if row["block_kind"] == "STUDY"

        and not block_keys([row]).issubset(
            source_keys
        )
    )

    lock_schedule_block(

        browser_student["user_id"],

        block["approved_block_id"],

        note="Current lock must survive restoration"
    )

    version = approve(
        browser_student,
        restore(browser_student, source)
    )

    locked = get_locked_blocks(
        browser_student["user_id"],
        browser_student["period_id"]
    )

    assert len(locked) == 1

    assert locked[0]["version_id"] == version

    assert locked[0]["start_at_utc"] == (
        block["start_at_utc"]
    )

    assert locked[0]["end_at_utc"] == (
        block["end_at_utc"]
    )

    assert locked[0]["lock_note"] == (
        "Current lock must survive restoration"
    )


def test_restore_cannot_remove_conflicting_lock(
    browser_student
):

    source, _ = create_changed_version(
        browser_student
    )

    block = next(
        row
        for row in active_blocks(browser_student)
        if row["block_kind"] == "STUDY"
    )

    lock_schedule_block(
        browser_student["user_id"],
        block["approved_block_id"]
    )

    change_workload(browser_student, 1)

    mark_changed(browser_student)

    before = active_version(browser_student)

    events = get_events(browser_student)

    with pytest.raises(ValueError):

        restore(browser_student, source)

    db.session.rollback()

    assert active_version(browser_student) == before

    assert get_events(browser_student) == events


# ========================================
# MIXED RESERVE RESTORATION
# ========================================

@pytest.mark.parametrize(
    "browser_student",
    [70],
    indirect=True
)
def test_restore_preserves_reserve_accounting(
    browser_student
):

    source = active_version(browser_student)

    change_workload(browser_student, 120)

    approve(
        browser_student,
        generate(browser_student)
    )

    assert booked_minutes(
        browser_student, "RESERVE"
    ) > 0

    proposal_id = restore(
        browser_student,
        source
    )

    approve(browser_student, proposal_id)

    for kind in ("NORMAL", "RESERVE"):

        assert ledger_balance(
            browser_student, kind
        ) == booked_minutes(
            browser_student, kind
        )

    assert booked_minutes(
        browser_student, "NORMAL"
    ) <= 126

    assert booked_minutes(
        browser_student, "RESERVE"
    ) <= 54


@pytest.mark.parametrize(
    "browser_student",
    [70],
    indirect=True
)
def test_restore_preserves_locked_reserve(
    browser_student
):

    source = active_version(browser_student)

    change_workload(browser_student, 120)

    approve(
        browser_student,
        generate(browser_student)
    )

    block = next(
        row
        for row in active_blocks(browser_student)
        if row["block_kind"] == "STUDY"
        and row["original_capacity_kind"] == "RESERVE"
    )

    lock_schedule_block(
        browser_student["user_id"],
        block["approved_block_id"]
    )

    approve(
        browser_student,
        restore(browser_student, source)
    )

    locked = get_locked_blocks(
        browser_student["user_id"],
        browser_student["period_id"]
    )

    assert len(locked) == 1

    assert locked[0]["original_capacity_kind"] == "RESERVE"

    assert locked[0]["start_at_utc"] == (
        block["start_at_utc"]
    )

    assert locked[0]["end_at_utc"] == (
        block["end_at_utc"]
    )


# ========================================
# HISTORICAL SESSION PROTECTION
# ========================================

def test_restore_source_excludes_elapsed_blocks(
    browser_student
):

    source, _ = create_changed_version(
        browser_student
    )

    rows = version_blocks(source)

    now = max(
        row["end_at_utc"]
        for row in rows
    ) + timedelta(minutes=1)

    version, items = load_restore_source(

        browser_student["user_id"],

        browser_student["period_id"],

        source,

        now
    )

    assert version["version_id"] == source

    assert items == []


# ========================================
# REPEATED RESTORATION
# ========================================

def test_repeated_restore_preserves_history(
    browser_student
):

    source, _ = create_changed_version(
        browser_student
    )

    first = approve(
        browser_student,
        restore(browser_student, source)
    )

    second = approve(
        browser_student,
        restore(browser_student, source)
    )

    assert first != second

    history = get_schedule_version_history(
        browser_student["user_id"],
        browser_student["period_id"]
    )

    assert len(history) == 4

    assert history[0]["version_number"] == 4

    assert sum(
        row["superseded_at_utc"] is None
        for row in history
    ) == 1


def test_repeated_restore_no_duplicate_capacity(
    browser_student
):

    source, _ = create_changed_version(
        browser_student
    )

    for _ in range(2):

        approve(
            browser_student,
            restore(browser_student, source)
        )

    events = get_events(browser_student)

    keys = [
        event["event_key"]
        for event in events
    ]

    assert len(keys) == len(set(keys))

    assert ledger_balance(
        browser_student, "NORMAL"
    ) == booked_minutes(
        browser_student, "NORMAL"
    )
