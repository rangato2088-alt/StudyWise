
import pytest

from test_capacity_accounting_service import (
    environment,
    browser_student,
    students,
    app,
    initialize
)

from app.extensions import db

from app.services.schedule_persistence_service import (
    execute,
    lock_schedule_period
)

from app.services.planning_period_service import (
    lock_student
)

from app.services.capacity_accounting_service import (
    record_approved_capacity_reservations
)


def version_id(env):

    return execute("""
        SELECT version_id
        FROM approved_schedule_versions
        WHERE period_id = :period_id
          AND superseded_at_utc IS NULL
    """, {

        "period_id": env["period_id"]

    }).scalar_one()


def events(env):

    return execute("""
        SELECT le.*
        FROM capacity_ledger_events le
        JOIN capacity_segments cs
            ON cs.capacity_segment_id =
               le.capacity_segment_id
        WHERE cs.period_id = :period_id
        ORDER BY le.ledger_event_id
    """, {

        "period_id": env["period_id"]

    }).mappings().all()


def reserve(env, commit=True):

    lock_student(env["user_id"])

    lock_schedule_period(

        env["user_id"],
        env["period_id"]

    )

    result = record_approved_capacity_reservations(

        env["user_id"],
        env["period_id"],
        version_id(env)

    )

    if commit:

        db.session.commit()

    return result


def test_approved_reservations_created(environment):

    initialize(environment)

    count = reserve(environment)

    assert count > 0

    assert len(events(environment)) == count


def test_reserved_event_kind(environment):

    initialize(environment)

    reserve(environment)

    assert all(

        event["event_kind"] == "RESERVED"

        for event in events(environment)

    )


def test_study_and_break_capacity_accounted(
    environment
):

    initialize(environment)

    reserve(environment)

    # The fixture contains 60 focus minutes
    # and 10 recommended break minutes.

    total = sum(

        event["affected_minutes"]

        for event in events(environment)

    )

    assert total == 70


def test_every_event_has_unique_key(environment):

    initialize(environment)

    reserve(environment)

    keys = [

        event["event_key"]

        for event in events(environment)

    ]

    assert len(keys) == len(set(keys))


def test_duplicate_reservations_prevented(environment):

    initialize(environment)

    first = reserve(environment)

    second = reserve(environment)

    assert first > 0

    assert second == 0

    assert len(events(environment)) == first


def test_reserve_placeholder_not_booked(environment):

    initialize(environment)

    reserve(environment)

    invalid = execute("""
        SELECT COUNT(*)
        FROM capacity_ledger_events le
        JOIN approved_schedule_blocks ab
            ON ab.approved_block_id =
               le.approved_block_id
        WHERE ab.version_id = :version_id
          AND ab.block_kind = 'RESERVE'
    """, {

        "version_id": version_id(environment)

    }).scalar()

    assert invalid == 0


def test_foreign_student_rejected(
    environment,
    students
):

    initialize(environment)

    with pytest.raises(ValueError):

        record_approved_capacity_reservations(

            students[1],

            environment["period_id"],

            version_id(environment)

        )

    db.session.rollback()


def test_missing_capacity_rejected(environment):

    with pytest.raises(

        ValueError,
        match="not been initialized"

    ):

        reserve(environment)

    db.session.rollback()


def test_reservation_rollback(environment):

    initialize(environment)

    reserve(environment, commit=False)

    assert events(environment)

    db.session.rollback()

    assert events(environment) == []


def test_capacity_provenance_mismatch(environment):

    initialize(environment)

    execute("""
        UPDATE approved_schedule_blocks
        SET original_capacity_kind = 'RESERVE'
        WHERE version_id = :version_id
          AND block_kind = 'STUDY'
    """, {

        "version_id": version_id(environment)

    })

    with pytest.raises(

        ValueError,
        match="capacity segment"

    ):

        reserve(environment)

    db.session.rollback()

    assert events(environment) == []


def test_capacity_segment_not_modified(environment):

    initialize(environment)

    query = """
        SELECT *
        FROM capacity_segments
        WHERE period_id = :period_id
        ORDER BY capacity_segment_id
    """

    params = {

        "period_id": environment["period_id"]

    }

    before = execute(

        query, params

    ).mappings().all()

    reserve(environment)

    after = execute(

        query, params

    ).mappings().all()

    assert before == after


def test_approved_workload_not_modified(environment):

    initialize(environment)

    query = """
        SELECT remaining_focus_minutes
        FROM executable_tasks
        WHERE task_id = :task_id
    """

    params = {

        "task_id": environment["task_id"]

    }

    before = execute(

        query, params

    ).scalar_one()

    reserve(environment)

    after = execute(

        query, params

    ).scalar_one()

    assert before == after
