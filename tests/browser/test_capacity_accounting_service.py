
from datetime import timedelta
from types import SimpleNamespace

import json
import pytest

from test_study_progress_browser import (
    app,
    students,
    browser_student
)

from app.extensions import db

from app.services.focus_capacity_service import (
    CapacityWindow
)

from app.services.planning_period_service import (
    lock_student
)

from app.services.schedule_persistence_service import (
    execute,
    utc_now,
    lock_schedule_period
)

from app.services.capacity_accounting_service import (
    capture_capacity_snapshot,
    validate_capacity_snapshot,
    initialize_approved_capacity,
    get_capacity_segments,
    get_original_capacity
)


NOW = utc_now().replace(
    second=0,
    microsecond=0
)


def window(start, end, kind):

    return CapacityWindow(

        NOW + timedelta(minutes=start),

        NOW + timedelta(minutes=end),

        kind

    )


def provider():

    return SimpleNamespace(

        normal_windows=[
            window(0, 80, "NORMAL")
        ],

        reserve_windows=[
            window(80, 100, "RESERVE")
        ]

    )


@pytest.fixture
def environment(browser_student):

    student = browser_student

    # Reset capacity for independent service tests.

    execute("""
        DELETE le
        FROM capacity_ledger_events le
        JOIN capacity_segments cs
            ON cs.capacity_segment_id =
               le.capacity_segment_id
        WHERE cs.period_id = :period_id
    """, {
        "period_id": student["period_id"]
    })

    execute("""
        DELETE FROM capacity_segments
        WHERE period_id = :period_id
    """, {
        "period_id": student["period_id"]
    })

    db.session.commit()


    proposal_id = execute("""
        SELECT approved_proposal_id
        FROM approved_schedule_versions
        WHERE period_id = :period_id
          AND superseded_at_utc IS NULL
    """, {

        "period_id": student["period_id"]

    }).scalar_one()

    try:

        yield {

            **student,

            "proposal_id": proposal_id

        }

    finally:

        db.session.rollback()

        execute("""
            DELETE le
            FROM capacity_ledger_events le
            JOIN capacity_segments cs
                ON cs.capacity_segment_id =
                   le.capacity_segment_id
            WHERE cs.period_id = :period_id
        """, {

            "period_id": student["period_id"]

        })

        execute("""
            DELETE FROM capacity_segments
            WHERE period_id = :period_id
        """, {

            "period_id": student["period_id"]

        })

        db.session.commit()


def initialize(env):

    lock_student(env["user_id"])

    lock_schedule_period(

        env["user_id"],

        env["period_id"]

    )

    result = initialize_approved_capacity(

        env["user_id"],

        env["period_id"],

        env["proposal_id"]

    )

    db.session.commit()

    return result


# ========================================
# CAPACITY SNAPSHOT TESTS
# ========================================

def test_capture_original_capacity():

    snapshot = capture_capacity_snapshot(
        provider()
    )

    assert len(snapshot) == 2

    assert snapshot[0]["kind"] == "NORMAL"

    assert snapshot[1]["kind"] == "RESERVE"


def test_snapshot_is_json_serializable():

    snapshot = capture_capacity_snapshot(
        provider()
    )

    assert json.loads(
        json.dumps(snapshot)
    ) == snapshot


def test_snapshot_preserves_exact_boundaries():

    snapshot = capture_capacity_snapshot(
        provider()
    )

    windows = validate_capacity_snapshot(
        snapshot
    )

    assert windows[0].minutes == 80

    assert windows[1].minutes == 20

    assert windows[0].end == windows[1].start


def test_invalid_capacity_kind_rejected():

    snapshot = capture_capacity_snapshot(
        provider()
    )

    snapshot[0]["kind"] = "UNKNOWN"

    with pytest.raises(ValueError):

        validate_capacity_snapshot(snapshot)


def test_invalid_duration_rejected():

    snapshot = capture_capacity_snapshot(
        provider()
    )

    snapshot[0]["end"] = snapshot[0]["start"]

    with pytest.raises(ValueError):

        validate_capacity_snapshot(snapshot)


def test_overlapping_segments_rejected():

    snapshot = capture_capacity_snapshot(
        provider()
    )

    snapshot[1]["start"] = snapshot[0]["start"]

    with pytest.raises(
        ValueError,
        match="overlap"
    ):

        validate_capacity_snapshot(snapshot)


def test_empty_snapshot():

    assert validate_capacity_snapshot([]) == []


def test_original_provider_unchanged():

    original = provider()

    before = list(
        original.normal_windows
    )

    capture_capacity_snapshot(original)

    assert original.normal_windows == before


# ========================================
# DATABASE INTEGRATION TESTS
# ========================================

def test_initial_proposal_contains_snapshot(
    environment
):

    raw = execute("""
        SELECT summary
        FROM schedule_proposals
        WHERE proposal_id = :proposal_id
    """, {

        "proposal_id": environment["proposal_id"]

    }).scalar_one()

    summary = json.loads(raw)

    assert summary["original_capacity_snapshot"]


def test_initialize_original_capacity(
    environment
):

    result = initialize(environment)

    assert result["normal_minutes"] == 180

    assert result["reserve_minutes"] == 0


def test_capacity_segments_persisted(
    environment
):

    initialize(environment)

    records = get_capacity_segments(

        environment["user_id"],

        environment["period_id"]

    )

    assert records

    assert records[0]["initial_capacity_kind"] == (
        "NORMAL"
    )


def test_repeated_initialization_no_duplicates(
    environment
):

    first = initialize(environment)

    before = get_capacity_segments(

        environment["user_id"],

        environment["period_id"]

    )

    second = initialize(environment)

    after = get_capacity_segments(

        environment["user_id"],

        environment["period_id"]

    )

    assert before == after

    assert first == second


def test_foreign_student_cannot_read_capacity(
    environment,
    students
):

    initialize(environment)

    result = get_capacity_segments(

        students[1],

        environment["period_id"]

    )

    assert result == []


def test_foreign_student_cannot_initialize(
    environment,
    students
):

    with pytest.raises(ValueError):

        initialize_approved_capacity(

            students[1],

            environment["period_id"],

            environment["proposal_id"]

        )

    db.session.rollback()


def test_original_capacity_retrievable(
    environment
):

    expected = initialize(environment)

    actual = get_original_capacity(

        environment["user_id"],

        environment["period_id"]

    )

    assert actual == expected


def test_capacity_initialization_does_not_change_calendar(
    environment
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

        "period_id": environment["period_id"]

    }

    before = [

        dict(row)

        for row in execute(
            query, params
        ).mappings().all()

    ]

    initialize(environment)

    after = [

        dict(row)

        for row in execute(
            query, params
        ).mappings().all()

    ]

    assert before == after


def test_capacity_initialization_rollback(
    environment
):

    lock_student(environment["user_id"])

    lock_schedule_period(

        environment["user_id"],

        environment["period_id"]

    )

    initialize_approved_capacity(

        environment["user_id"],

        environment["period_id"],

        environment["proposal_id"]

    )

    db.session.rollback()

    records = get_capacity_segments(

        environment["user_id"],

        environment["period_id"]

    )

    assert records == []


def test_legacy_proposal_without_snapshot_rejected(
    environment
):

    raw = execute("""
        SELECT summary
        FROM schedule_proposals
        WHERE proposal_id = :proposal_id
    """, {

        "proposal_id": environment["proposal_id"]

    }).scalar_one()

    summary = json.loads(raw)

    summary.pop(
        "original_capacity_snapshot"
    )

    execute("""
        UPDATE schedule_proposals
        SET summary = :summary
        WHERE proposal_id = :proposal_id
    """, {

        "proposal_id": environment["proposal_id"],

        "summary": json.dumps(summary)

    })

    with pytest.raises(

        ValueError,

        match="Legacy schedule reconciliation"

    ):

        initialize_approved_capacity(

            environment["user_id"],

            environment["period_id"],

            environment["proposal_id"]

        )

    db.session.rollback()
