import pytest
from dataclasses import FrozenInstanceError
from test_what_if_scenario_management import app, students, browser_student, student, create, revision
from test_what_if_adjustments import scenario, hypothetical, future_interval, study_block
from test_recovery_approval_service import active_version, get_events
from test_dependency_service import make_task
from app.extensions import db
from app.services.schedule_persistence_service import execute
from app.services.dependency_service import create_dependency
from app.services.schedule_lock_service import lock_schedule_block
from app.services.what_if_scenario_service import discard_scenario
from app.services.what_if_adjustment_service import set_allocation, set_task_workload, add_availability_adjustment, add_missed_block
from app.services.what_if_snapshot_service import capture_scenario_snapshot, load_locked_snapshot


def capture(student, scenario):
    return capture_scenario_snapshot(student['user_id'], scenario)


def test_snapshot_identity(student, scenario):
    result = capture(student, scenario)
    assert result.user_id == student['user_id']
    assert result.period_id == student['period_id']
    assert result.scenario_id == scenario
    assert result.input_revision == revision(student)
    assert result.base_version_id == active_version(student)


def test_snapshot_academic_inputs(student, scenario):
    result = capture(student, scenario)
    unit = result.units[student['task_id']]
    assert unit['remaining_focus_minutes'] == 60
    assert result.parents[unit['main_task_id']]['title'] == student['title']
    assert result.total_remaining_focus_minutes == 60
    assert result.preferences['study_style'] == '25_5'


def test_snapshot_availability(student, scenario):
    result = capture(student, scenario)
    assert len(result.availability) == 1
    row = result.availability[0]
    assert (row['end_at_utc'] - row['start_at_utc']).total_seconds() == 10800


def test_snapshot_capacity(student, scenario):
    result = capture(student, scenario)
    assert result.capacity_segments
    assert sum((r['end_at_utc'] - r['start_at_utc']).total_seconds()
               for r in result.capacity_segments) == 10800


def test_snapshot_immutable(student, scenario):
    result = capture(student, scenario)
    with pytest.raises(FrozenInstanceError):
        result.scenario_id = 0
    with pytest.raises(TypeError):
        result.units[student['task_id']]['remaining_focus_minutes'] = 999
    with pytest.raises(TypeError):
        result.period['allocation_percent'] = 70
    with pytest.raises(TypeError):
        result.adjustments['workload'] = ()


def test_snapshot_survives_session_removal(student, scenario):
    result = capture(student, scenario)
    db.session.remove()
    assert result.units[student['task_id']]['remaining_focus_minutes'] == 60
    assert result.approved_blocks


def test_snapshot_stays_independent_after_real_change(student, scenario):
    before = capture(student, scenario)
    execute('UPDATE executable_tasks SET remaining_focus_minutes=90 WHERE task_id=:id', {'id': student['task_id']})
    db.session.commit()
    after = capture(student, scenario)
    assert before.total_remaining_focus_minutes == 60
    assert after.total_remaining_focus_minutes == 90


def test_snapshot_captures_all_adjustments(student, scenario):
    uid = student['user_id']
    set_allocation(uid, scenario, 70)
    set_task_workload(uid, scenario, student['task_id'], 120)
    hypothetical(student, scenario)
    start, end = future_interval(student)
    add_availability_adjustment(uid, scenario, 'REMOVE', start, end)
    add_missed_block(uid, scenario, study_block(student)['approved_block_id'])
    result = capture(student, scenario)
    assert all(len(result.adjustments[key]) == 1 for key in result.adjustments)
    assert result.total_remaining_focus_minutes == 60
    assert result.period['allocation_percent'] == 100


def test_snapshot_lock(student, scenario):
    bid = study_block(student)['approved_block_id']
    lock_schedule_block(student['user_id'], bid)
    result = capture(student, scenario)
    assert [row['approved_block_id'] for row in result.locked_blocks] == [bid]


def test_snapshot_dependencies(student, scenario):
    _, other = make_task(student['user_id'], 'Snapshot dependency')
    create_dependency(student['user_id'], student['task_id'], other)
    result = capture(student, scenario)
    assert (student['task_id'], other) in result.dependencies
    assert other in result.units


def test_snapshot_foreign_rejected(student, students, scenario):
    with pytest.raises(ValueError):
        capture_scenario_snapshot(students[1], scenario)


def test_snapshot_discarded_rejected(student, scenario):
    discard_scenario(student['user_id'], scenario)
    with pytest.raises(ValueError):
        capture(student, scenario)


def test_snapshot_closed_period_rejected(student, scenario):
    execute("UPDATE planning_periods SET period_status='CLOSED' WHERE period_id=:id", {'id': student['period_id']})
    db.session.commit()
    with pytest.raises(ValueError):
        capture(student, scenario)


def test_snapshot_does_not_modify_calendar(student, scenario):
    before = (revision(student), active_version(student), get_events(student))
    capture(student, scenario)
    assert (revision(student), active_version(student), get_events(student)) == before


def test_snapshot_load_leaves_transaction_open(student, scenario):
    result = load_locked_snapshot(student['user_id'], scenario)
    assert db.session().in_transaction()
    assert result.pending_activity_count == 0
    db.session.rollback()
