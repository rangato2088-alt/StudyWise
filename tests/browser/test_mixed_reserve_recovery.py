
import pytest

from datetime import timedelta

from test_recovery_approval_service import (
    app,
    students,
    browser_student,
    generate,
    approve,
    proposal,
    active_version,
    get_events
)

from app.extensions import db

from app.services import (
    recovery_approval_service as recovery,
    recovery_persistence_service as persistence
)

from app.services.schedule_persistence_service import (
    execute
)

from app.services.capacity_accounting_service import (
    get_original_capacity
)

from app.services.schedule_lock_service import (
    lock_schedule_block,
    get_locked_blocks
)

from app.services.schedule_replacement_service import (
    approve_replacement_proposal
)

from app.services.recovery_snapshot_service import (
    get_recovery_snapshot
)

from app.services.historical_capacity_service import (
    settle_historical_reservations
)


pytestmark = pytest.mark.parametrize(
    "browser_student",
    [70],
    indirect=True
)


def change_workload(student, minutes):

    execute("""
        UPDATE executable_tasks
        SET remaining_focus_minutes = :minutes
        WHERE task_id = :task_id
    """, {

        "minutes": minutes,

        "task_id": student["task_id"]

    })

    db.session.commit()


def active_blocks(student):

    return execute("""
        SELECT ab.*
        FROM approved_schedule_blocks ab
        JOIN approved_schedule_versions av
            ON av.version_id = ab.version_id
        WHERE av.period_id = :period_id
          AND av.superseded_at_utc IS NULL
        ORDER BY ab.start_at_utc
    """, {

        "period_id": student["period_id"]

    }).mappings().all()


def booked_minutes(student, kind):

    return sum(

        int(
            (
                row["end_at_utc"]
                - row["start_at_utc"]
            ).total_seconds() // 60
        )

        for row in active_blocks(student)

        if row["original_capacity_kind"] == kind

        and row["block_kind"] in ("STUDY", "BREAK")

    )


def ledger_balance(student, kind):

    rows = execute("""
        SELECT le.event_kind, le.affected_minutes
        FROM capacity_ledger_events le
        JOIN capacity_segments cs
            ON cs.capacity_segment_id =
               le.capacity_segment_id
        WHERE cs.period_id = :period_id
          AND cs.initial_capacity_kind = :kind
    """, {

        "period_id": student["period_id"],

        "kind": kind

    }).mappings().all()

    signs = {

        "RESERVED": 1,

        "RELEASED": -1,

        "CONSUMED": -1,

        "EXPIRED": -1

    }

    return sum(

        signs[row["event_kind"]]
        * row["affected_minutes"]

        for row in rows

    )


def approve_with_reserve(student):

    change_workload(student, 120)

    proposal_id = generate(student)

    approve(student, proposal_id)

    assert booked_minutes(student, "RESERVE") > 0

    return proposal_id


# ========================================
# ORIGINAL CAPACITY
# ========================================

def test_mixed_original_capacity(browser_student):

    capacity = get_original_capacity(

        browser_student["user_id"],

        browser_student["period_id"]

    )

    assert capacity["normal_minutes"] == 126

    assert capacity["reserve_minutes"] == 54


def test_initial_reserve_is_protected(browser_student):

    assert booked_minutes(
        browser_student, "NORMAL"
    ) == 70

    assert booked_minutes(
        browser_student, "RESERVE"
    ) == 0

    assert ledger_balance(
        browser_student, "RESERVE"
    ) == 0


# ========================================
# RESERVE ALLOCATION
# ========================================

def test_recovery_preserves_unused_reserve(
    browser_student
):

    proposal_id = generate(browser_student)

    approve(browser_student, proposal_id)

    assert booked_minutes(
        browser_student, "RESERVE"
    ) == 0


def test_recovery_uses_reserve_when_needed(
    browser_student
):

    proposal_id = approve_with_reserve(
        browser_student
    )

    result = proposal(
        browser_student,
        proposal_id
    )

    assert result["summary"][
        "reserve_consumed_minutes"
    ] > 0

    assert result["summary"][
        "unscheduled_focus_minutes"
    ] == 0


def test_reserve_ledger_matches_calendar(
    browser_student
):

    approve_with_reserve(browser_student)

    for kind in ("NORMAL", "RESERVE"):

        assert ledger_balance(
            browser_student, kind
        ) == booked_minutes(
            browser_student, kind
        )


def test_reserve_never_exceeds_original_capacity(
    browser_student
):

    change_workload(browser_student, 300)

    proposal_id = generate(browser_student)

    approve(browser_student, proposal_id)

    assert booked_minutes(
        browser_student, "NORMAL"
    ) <= 126

    assert booked_minutes(
        browser_student, "RESERVE"
    ) <= 54

    assert proposal(
        browser_student, proposal_id
    )["summary"]["unscheduled_focus_minutes"] > 0


# ========================================
# REPEATED RECOVERY
# ========================================

def test_second_recovery_no_duplicate_reserve(
    browser_student
):

    approve_with_reserve(browser_student)

    before = booked_minutes(
        browser_student, "RESERVE"
    )

    approve(
        browser_student,
        generate(browser_student)
    )

    assert booked_minutes(
        browser_student, "RESERVE"
    ) == before

    assert ledger_balance(
        browser_student, "RESERVE"
    ) == before


def test_locked_reserve_session_preserved(
    browser_student
):

    approve_with_reserve(browser_student)

    block = next(

        row

        for row in active_blocks(browser_student)

        if row["original_capacity_kind"] == "RESERVE"

        and row["block_kind"] == "STUDY"

    )

    lock_schedule_block(

        browser_student["user_id"],

        block["approved_block_id"],

        note="Protect reserve study"

    )

    approve(
        browser_student,
        generate(browser_student)
    )

    locked = get_locked_blocks(

        browser_student["user_id"],

        browser_student["period_id"]

    )

    assert len(locked) == 1

    assert locked[0]["original_capacity_kind"] == "RESERVE"

    assert locked[0]["start_at_utc"] == block["start_at_utc"]

    assert locked[0]["end_at_utc"] == block["end_at_utc"]

    assert locked[0]["task_id"] == block["task_id"]


def test_completed_task_releases_reserve(
    browser_student
):

    approve_with_reserve(browser_student)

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

    approve(
        browser_student,
        generate(browser_student)
    )

    assert booked_minutes(
        browser_student, "RESERVE"
    ) == 0

    assert ledger_balance(
        browser_student, "RESERVE"
    ) == 0


# ========================================
# HISTORICAL RESERVE SETTLEMENT
# ========================================

def test_elapsed_reserve_is_expired(
    browser_student
):

    approve_with_reserve(browser_student)

    reserve_before = booked_minutes(
        browser_student, "RESERVE"
    )

    now = max(

        row["end_at_utc"]

        for row in active_blocks(browser_student)

    ) + timedelta(minutes=1)

    snapshot = get_recovery_snapshot(

        browser_student["user_id"],

        browser_student["period_id"],

        now=now

    )

    settle_historical_reservations(snapshot, now)

    expired = execute("""
        SELECT COALESCE(SUM(le.affected_minutes), 0)
        FROM capacity_ledger_events le
        JOIN capacity_segments cs
            ON cs.capacity_segment_id =
               le.capacity_segment_id
        WHERE cs.period_id = :period_id
          AND cs.initial_capacity_kind = 'RESERVE'
          AND le.event_kind = 'EXPIRED'
    """, {

        "period_id": browser_student["period_id"]

    }).scalar_one()

    assert expired == reserve_before

    assert ledger_balance(
        browser_student, "RESERVE"
    ) == 0

    db.session.rollback()


# ========================================
# TRANSACTION PROTECTION
# ========================================

def test_reserve_approval_rollback(
    browser_student,
    monkeypatch
):

    change_workload(browser_student, 120)

    proposal_id = generate(browser_student)

    before_events = get_events(browser_student)

    before_version = active_version(browser_student)

    original = recovery.record_approved_capacity_reservations

    def fail(*args, **kwargs):

        original(*args, **kwargs)

        raise RuntimeError("Simulated reserve approval failure")

    monkeypatch.setattr(

        recovery,

        "record_approved_capacity_reservations",

        fail

    )

    with pytest.raises(
        RuntimeError,
        match="Simulated reserve approval failure"
    ):

        approve(browser_student, proposal_id)

    assert active_version(
        browser_student
    ) == before_version

    assert get_events(
        browser_student
    ) == before_events

    assert proposal(

        browser_student,

        proposal_id

    )["proposal_status"] == "READY"


# ========================================
# LEGACY APPROVAL PROTECTION
# ========================================

def test_legacy_approval_cannot_bypass_recovery(
    browser_student
):

    change_workload(browser_student, 120)

    proposal_id = generate(browser_student)

    before = active_version(browser_student)

    with pytest.raises(
        ValueError,
        match="secure recovery approval"
    ):

        approve_replacement_proposal(

            browser_student["user_id"],

            proposal_id

        )

    assert active_version(browser_student) == before

    assert proposal(

        browser_student,

        proposal_id

    )["proposal_status"] == "READY"
