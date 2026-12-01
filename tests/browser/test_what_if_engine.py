from dataclasses import replace
from datetime import timedelta
import pytest
from test_what_if_snapshot import app, students, browser_student, student, scenario, capture
from test_what_if_adjustments import hypothetical, study_block
from test_recovery_approval_service import active_version, get_events
from test_what_if_scenario_management import revision
from app.services.what_if_adjustment_service import (set_allocation, set_task_workload,
    add_missed_block, add_availability_adjustment)
from app.services.what_if_snapshot_service import freeze
from app.services.what_if_engine_service import simulate_snapshot, generate_scenario_preview
from app.services.schedule_lock_service import lock_schedule_block
from app.services.schedule_persistence_service import execute


def preview(student, scenario):
    return generate_scenario_preview(student['user_id'], scenario)


def test_integrated_baseline(student, scenario):
    result = preview(student, scenario)
    assert result['scheduled_focus_minutes'] == 60
    assert result['unscheduled_focus_minutes'] == 0
    assert result['capacity_mode'] == 'PROJECTED_ONLY'


def test_integrated_workload(student, scenario):
    set_task_workload(student['user_id'], scenario, student['task_id'], 90)
    assert preview(student, scenario)['scheduled_focus_minutes'] == 90


def test_integrated_hypothetical(student, scenario):
    hid = hypothetical(student, scenario)
    r = preview(student, scenario)
    assert r['total_remaining_focus_minutes'] == 150
    assert r['scheduled_focus_minutes'] + r['unscheduled_focus_minutes'] == 150
    assert any(x['hypothetical_task_id'] == hid for x in r['sessions'])


def test_integrated_missed(student, scenario):
    b = study_block(student)
    add_missed_block(student['user_id'], scenario, b['approved_block_id'])
    r = preview(student, scenario)
    assert r['total_remaining_focus_minutes'] == 60
    assert r['scheduled_focus_minutes'] == 60
    assert all(x.end <= b['start_at_utc'] or x.start >= b['end_at_utc'] for x in r['schedule'].blocks)


def test_integrated_reserve(student, scenario):
    uid = student['user_id']
    set_allocation(uid, scenario, 70)
    set_task_workload(uid, scenario, student['task_id'], 120)
    r = preview(student, scenario)
    assert r['scheduled_focus_minutes'] == 120
    assert r['projected_reserve_booked_minutes'] > 0
    assert r['projected_reserve_booked_minutes'] + r['projected_reserve_remaining_minutes'] == 54


def test_combined_adjustments(student, scenario):
    uid = student['user_id']
    b = study_block(student)
    set_allocation(uid, scenario, 80)
    set_task_workload(uid, scenario, student['task_id'], 90)
    hypothetical(student, scenario)
    add_missed_block(uid, scenario, b['approved_block_id'])
    start = b['start_at_utc'] + timedelta(days=1)
    add_availability_adjustment(uid, scenario, 'ADD', start, start + timedelta(hours=3))
    add_availability_adjustment(uid, scenario, 'REMOVE', b['start_at_utc'], b['end_at_utc'])
    r = preview(student, scenario)
    assert r['total_remaining_focus_minutes'] == 180
    assert r['scheduled_focus_minutes'] + r['unscheduled_focus_minutes'] == 180
    assert r['capacity']['capacity']['total_available_minutes'] == 335
    assert r['capacity']['allocation_percent'] == 80
    assert all(x.end <= b['start_at_utc'] or x.start >= b['end_at_utc'] for x in r['schedule'].blocks)


def test_current_lock_preserved(student, scenario):
    b = study_block(student)
    lock_schedule_block(student['user_id'], b['approved_block_id'])
    r = preview(student, scenario)
    assert any(x['locked'] and x['start_at_utc'] == b['start_at_utc'] and x['end_at_utc'] == b['end_at_utc'] for x in r['sessions'])


def test_conflicting_workload_rejected(student, scenario):
    b = study_block(student)
    lock_schedule_block(student['user_id'], b['approved_block_id'])
    set_task_workload(student['user_id'], scenario, student['task_id'], 1)
    with pytest.raises(ValueError, match='lock'):
        preview(student, scenario)


def test_pending_activity_rejected(student, scenario):
    s = replace(capture(student, scenario), pending_activity_count=1)
    with pytest.raises(ValueError, match='activity'):
        simulate_snapshot(s)


def test_used_future_rejected(student, scenario):
    s = capture(student, scenario)
    b = study_block(student)
    blocks = freeze([dict(x, has_activity=True) if x['approved_block_id'] == b['approved_block_id'] else x for x in s.approved_blocks])
    with pytest.raises(ValueError, match='used future'):
        simulate_snapshot(replace(s, approved_blocks=blocks))


def test_baseline_ignores_adjustments(student, scenario):
    hypothetical(student, scenario)
    r = simulate_snapshot(capture(student, scenario), apply_adjustments=False)
    assert r['total_remaining_focus_minutes'] == 60
    assert r['scheduled_focus_minutes'] == 60


def test_preview_isolation(student, scenario):
    uid = student['user_id']
    before = (revision(student), active_version(student), get_events(student))
    set_task_workload(uid, scenario, student['task_id'], 120)
    hypothetical(student, scenario)
    preview(student, scenario)
    assert (revision(student), active_version(student), get_events(student)) == before
    assert execute('SELECT remaining_focus_minutes FROM executable_tasks WHERE task_id=:id', {'id': student['task_id']}).scalar_one() == 60
    assert execute('SELECT COUNT(*) FROM main_tasks WHERE user_id=:id', {'id': uid}).scalar_one() == 1
