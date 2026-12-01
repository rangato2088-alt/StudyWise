
import pytest

from test_study_progress_browser import (
    app,
    students,
    browser_student
)

from app.services.schedule_persistence_service import (
    execute
)

from app.services.capacity_accounting_service import (
    get_capacity_segments,
    get_original_capacity,
    record_approved_capacity_reservations
)

from app.extensions import db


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


def test_approval_automatically_initializes_capacity(
    browser_student
):

    records = get_capacity_segments(

        browser_student["user_id"],

        browser_student["period_id"]

    )

    assert records


def test_original_capacity_preserved(browser_student):

    result = get_original_capacity(

        browser_student["user_id"],

        browser_student["period_id"]

    )

    assert result["normal_minutes"] == 180

    assert result["reserve_minutes"] == 0


def test_approval_automatically_creates_ledger_events(
    browser_student
):

    events = get_events(browser_student)

    assert events

    assert all(

        event["event_kind"] == "RESERVED"

        for event in events

    )


def test_automatic_reservation_minutes(
    browser_student
):

    events = get_events(browser_student)

    assert sum(

        event["affected_minutes"]

        for event in events

    ) == 70


def test_every_study_and_break_has_reservation(
    browser_student
):

    blocks = execute("""
        SELECT ab.approved_block_id
        FROM approved_schedule_blocks ab
        JOIN approved_schedule_versions av
            ON av.version_id = ab.version_id
        WHERE av.period_id = :period_id
          AND av.superseded_at_utc IS NULL
          AND ab.block_kind IN ('STUDY', 'BREAK')
    """, {

        "period_id": browser_student["period_id"]

    }).scalars().all()

    event_ids = [

        event["approved_block_id"]

        for event in get_events(browser_student)

    ]

    assert sorted(blocks) == sorted(event_ids)


def test_repeated_reservation_does_not_duplicate(
    browser_student
):

    version_id = execute("""
        SELECT version_id
        FROM approved_schedule_versions
        WHERE period_id = :period_id
          AND superseded_at_utc IS NULL
    """, {

        "period_id": browser_student["period_id"]

    }).scalar_one()

    from app.services.planning_period_service import (
        lock_student
    )

    from app.services.schedule_persistence_service import (
        lock_schedule_period
    )

    lock_student(browser_student["user_id"])

    lock_schedule_period(

        browser_student["user_id"],

        browser_student["period_id"]

    )

    created = record_approved_capacity_reservations(

        browser_student["user_id"],

        browser_student["period_id"],

        version_id

    )

    db.session.commit()

    assert created == 0
