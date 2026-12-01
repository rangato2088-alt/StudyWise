
import pytest

from datetime import timedelta

from test_what_if_scenario_management import (
    app,
    students,
    browser_student,
    student,
    create,
    get,
    revision
)

from test_mixed_reserve_recovery import (
    active_blocks
)

from test_recovery_approval_service import (
    active_version,
    get_events
)

from app.extensions import db

from app.services.schedule_persistence_service import (
    execute,
    utc_now
)

from app.services.what_if_scenario_service import (
    discard_scenario
)

from app.services.schedule_lock_service import (
    lock_schedule_block
)

from app.services.what_if_adjustment_service import (
    set_allocation,
    clear_allocation,
    add_availability_adjustment,
    remove_availability_adjustment,
    set_task_workload,
    clear_task_workload,
    add_hypothetical_task,
    remove_hypothetical_task,
    add_missed_block,
    remove_missed_block,
    get_adjustments
)


@pytest.fixture
def scenario(student):

    return create(student)


def adjustments(student, scenario):

    return get_adjustments(
        student["user_id"],
        scenario
    )


def study_block(student):

    return next(
        row
        for row in active_blocks(student)
        if row["block_kind"] == "STUDY"
    )


def future_interval(student):

    start = study_block(student)["start_at_utc"]

    return start, start + timedelta(minutes=30)


def hypothetical(student, scenario):

    return add_hypothetical_task(
        user_id=student["user_id"],
        scenario_id=scenario,
        title="Simulated assignment",
        task_type_id=1,
        importance=4,
        difficulty=3,
        estimated_focus_minutes=90
    )


# ========================================
# ALLOCATION
# ========================================

@pytest.mark.parametrize(
    "percent",
    [70, 80, 90, 100]
)
def test_valid_allocation(student, scenario, percent):

    set_allocation(
        student["user_id"], scenario, percent
    )

    assert adjustments(
        student, scenario
    )["allocation"][0][
        "proposed_allocation_percent"
    ] == percent


@pytest.mark.parametrize(
    "percent",
    [50, 110, True, "80"]
)
def test_invalid_allocation(student, scenario, percent):

    with pytest.raises(ValueError):

        set_allocation(
            student["user_id"], scenario, percent
        )


def test_replace_allocation(student, scenario):

    for percent in (70, 90):

        set_allocation(
            student["user_id"], scenario, percent
        )

    rows = adjustments(student, scenario)["allocation"]

    assert len(rows) == 1

    assert rows[0]["proposed_allocation_percent"] == 90


def test_clear_allocation(student, scenario):

    set_allocation(
        student["user_id"], scenario, 80
    )

    clear_allocation(
        student["user_id"], scenario
    )

    assert adjustments(
        student, scenario
    )["allocation"] == []


# ========================================
# AVAILABILITY
# ========================================

@pytest.mark.parametrize("kind", ["ADD", "REMOVE"])
def test_availability(student, scenario, kind):

    start, end = future_interval(student)

    add_availability_adjustment(
        student["user_id"],
        scenario,
        kind,
        start,
        end
    )

    rows = adjustments(
        student, scenario
    )["availability"]

    assert len(rows) == 1

    assert rows[0]["adjustment_kind"] == kind


def test_overlapping_adjustment_rejected(
    student, scenario
):

    start, end = future_interval(student)

    add_availability_adjustment(
        student["user_id"],
        scenario,
        "ADD",
        start,
        end
    )

    with pytest.raises(ValueError):

        add_availability_adjustment(
            student["user_id"],
            scenario,
            "REMOVE",
            start,
            end
        )


def test_past_availability_rejected(student, scenario):

    start = (
        utc_now() - timedelta(days=1)
    ).replace(second=0, microsecond=0)

    with pytest.raises(ValueError):

        add_availability_adjustment(
            student["user_id"],
            scenario,
            "ADD",
            start,
            start + timedelta(hours=1)
        )


def test_outside_period_rejected(student, scenario):

    start, end = future_interval(student)

    with pytest.raises(ValueError):

        add_availability_adjustment(
            student["user_id"],
            scenario,
            "ADD",
            start + timedelta(days=30),
            end + timedelta(days=30)
        )


def test_remove_availability(student, scenario):

    start, end = future_interval(student)

    adjustment_id = add_availability_adjustment(
        student["user_id"],
        scenario,
        "REMOVE",
        start,
        end
    )

    remove_availability_adjustment(
        student["user_id"],
        scenario,
        adjustment_id
    )

    assert adjustments(
        student, scenario
    )["availability"] == []


# ========================================
# WORKLOAD
# ========================================

def test_set_workload(student, scenario):

    set_task_workload(
        student["user_id"],
        scenario,
        student["task_id"],
        120
    )

    rows = adjustments(
        student, scenario
    )["workload"]

    assert rows[0][
        "proposed_remaining_focus_minutes"
    ] == 120


@pytest.mark.parametrize("minutes", [-1, 0, True])
def test_invalid_workload(
    student, scenario, minutes
):

    with pytest.raises(ValueError):

        set_task_workload(
            student["user_id"],
            scenario,
            student["task_id"],
            minutes
        )


def test_workload_update_and_clear(student, scenario):

    for minutes in (90, 120):

        set_task_workload(
            student["user_id"],
            scenario,
            student["task_id"],
            minutes
        )

    assert len(
        adjustments(student, scenario)["workload"]
    ) == 1

    clear_task_workload(
        student["user_id"],
        scenario,
        student["task_id"]
    )

    assert adjustments(
        student, scenario
    )["workload"] == []


def test_real_workload_unchanged(student, scenario):

    set_task_workload(
        student["user_id"],
        scenario,
        student["task_id"],
        120
    )

    real_minutes = execute("""
        SELECT remaining_focus_minutes
        FROM executable_tasks
        WHERE task_id = :task_id
    """, {
        "task_id": student["task_id"]
    }).scalar_one()

    assert real_minutes == 60


def test_completed_workload_rejected(
    student, scenario
):

    execute("""
        UPDATE executable_tasks
        SET progress_state = 'COMPLETED',
            remaining_focus_minutes = 0,
            completed_at_utc = UTC_TIMESTAMP(3)
        WHERE task_id = :task_id
    """, {
        "task_id": student["task_id"]
    })

    db.session.commit()

    with pytest.raises(ValueError):

        set_task_workload(
            student["user_id"],
            scenario,
            student["task_id"],
            120
        )


# ========================================
# HYPOTHETICAL TASKS
# ========================================

def test_add_hypothetical_task(student, scenario):

    task_id = hypothetical(student, scenario)

    rows = adjustments(
        student, scenario
    )["hypothetical_tasks"]

    assert len(rows) == 1

    assert rows[0]["hypothetical_task_id"] == task_id

    assert rows[0]["estimated_focus_minutes"] == 90


def test_remove_hypothetical_task(student, scenario):

    task_id = hypothetical(student, scenario)

    remove_hypothetical_task(
        student["user_id"],
        scenario,
        task_id
    )

    assert adjustments(
        student, scenario
    )["hypothetical_tasks"] == []


def test_hypothetical_creates_no_real_task(
    student, scenario
):

    def count():

        return execute("""
            SELECT COUNT(*)
            FROM main_tasks
            WHERE user_id = :user_id
        """, {
            "user_id": student["user_id"]
        }).scalar_one()

    before = count()

    hypothetical(student, scenario)

    assert count() == before


# ========================================
# MISSED SESSIONS
# ========================================

def test_add_missed_session(student, scenario):

    block = study_block(student)

    add_missed_block(
        student["user_id"],
        scenario,
        block["approved_block_id"]
    )

    assert len(
        adjustments(student, scenario)["missed_blocks"]
    ) == 1


def test_duplicate_missed_rejected(student, scenario):

    block_id = study_block(
        student
    )["approved_block_id"]

    add_missed_block(
        student["user_id"], scenario, block_id
    )

    with pytest.raises(ValueError):

        add_missed_block(
            student["user_id"], scenario, block_id
        )


def test_locked_missed_rejected(student, scenario):

    block_id = study_block(
        student
    )["approved_block_id"]

    lock_schedule_block(
        student["user_id"], block_id
    )

    with pytest.raises(ValueError):

        add_missed_block(
            student["user_id"], scenario, block_id
        )


def test_remove_missed_session(student, scenario):

    block_id = study_block(
        student
    )["approved_block_id"]

    add_missed_block(
        student["user_id"], scenario, block_id
    )

    remove_missed_block(
        student["user_id"], scenario, block_id
    )

    assert adjustments(
        student, scenario
    )["missed_blocks"] == []


# ========================================
# OWNERSHIP AND LIFECYCLE
# ========================================

def test_foreign_adjustment_rejected(
    student, students, scenario
):

    with pytest.raises(ValueError):

        set_allocation(
            students[1], scenario, 80
        )


def test_foreign_read_rejected(
    student, students, scenario
):

    with pytest.raises(ValueError):

        get_adjustments(
            students[1], scenario
        )


def test_discarded_adjustment_rejected(
    student, scenario
):

    discard_scenario(
        student["user_id"], scenario
    )

    with pytest.raises(ValueError):

        set_allocation(
            student["user_id"], scenario, 80
        )


def test_adjustment_invalidates_preview(
    student, scenario
):

    now = utc_now()

    result = execute("""
        INSERT INTO schedule_proposals (
            period_id,
            scenario_id,
            source_input_revision,
            proposal_reason,
            proposal_status,
            created_at_utc
        )
        VALUES (
            :period_id,
            :scenario_id,
            :revision,
            'WHAT_IF',
            'READY',
            :now
        )
    """, {
        "period_id": student["period_id"],
        "scenario_id": scenario,
        "revision": revision(student),
        "now": now
    })

    proposal_id = result.lastrowid

    execute("""
        UPDATE what_if_scenarios
        SET scenario_status = 'PREVIEWED'
        WHERE scenario_id = :scenario_id
    """, {
        "scenario_id": scenario
    })

    db.session.commit()

    set_allocation(
        student["user_id"], scenario, 80
    )

    status = execute("""
        SELECT proposal_status
        FROM schedule_proposals
        WHERE proposal_id = :proposal_id
    """, {
        "proposal_id": proposal_id
    }).scalar_one()

    assert status == "STALE"

    assert get(
        student, scenario
    )["scenario_status"] == "DRAFT"


# ========================================
# COMPLETE ISOLATION
# ========================================

def test_adjustments_preserve_real_data(
    student, scenario
):

    before_revision = revision(student)

    before_version = active_version(student)

    before_events = get_events(student)

    before_blocks = active_blocks(student)

    set_allocation(
        student["user_id"], scenario, 70
    )

    set_task_workload(
        student["user_id"],
        scenario,
        student["task_id"],
        120
    )

    hypothetical(student, scenario)

    start, end = future_interval(student)

    add_availability_adjustment(
        student["user_id"],
        scenario,
        "REMOVE",
        start,
        end
    )

    add_missed_block(
        student["user_id"],
        scenario,
        study_block(student)["approved_block_id"]
    )

    assert revision(student) == before_revision

    assert active_version(student) == before_version

    assert get_events(student) == before_events

    assert active_blocks(student) == before_blocks
