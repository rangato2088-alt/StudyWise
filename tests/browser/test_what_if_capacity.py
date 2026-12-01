from dataclasses import replace
from datetime import timedelta
import pytest
from test_what_if_snapshot import app, students, browser_student, student, scenario, capture
from app.services.what_if_adjustment_service import set_allocation, add_availability_adjustment
from app.services.what_if_snapshot_service import freeze
from app.services.what_if_capacity_service import build_scenario_capacity
from app.services.what_if_foundation_service import build_scenario_foundation
from app.services.schedule_lock_service import lock_schedule_block
from test_recovery_approval_service import get_events, active_version
from app.algorithms.continuous_scheduling_engine import ContinuousSchedulingEngine


def bounds(student, scenario):
    row = capture(student, scenario).availability[0]
    return row['start_at_utc'], row['end_at_utc']


def edit(student, scenario, kind, start, end):
    add_availability_adjustment(student['user_id'], scenario, kind, start, end)
    return build_scenario_capacity(capture(student, scenario))


def test_baseline(student, scenario):
    result = build_scenario_capacity(capture(student, scenario))
    assert result['capacity']['total_available_minutes'] == 180
    assert result['capacity']['reserve_minutes'] == 0
    assert result['capacity'] == result['baseline_capacity']


@pytest.mark.parametrize('percent', [70,80,90,100])
def test_allocation(student, scenario, percent):
    set_allocation(student['user_id'], scenario, percent)
    result = build_scenario_capacity(capture(student, scenario))
    assert result['capacity']['normal_minutes'] == 180*percent//100
    assert result['capacity']['reserve_minutes'] == 180-180*percent//100
    assert result['baseline_allocation_percent'] == 100


def test_add(student, scenario):
    _, end = bounds(student, scenario)
    result = edit(student, scenario, 'ADD', end, end+timedelta(hours=1))
    assert result['added_minutes'] == 60
    assert result['capacity']['total_available_minutes'] == 240


def test_overlap_add_no_double_count(student, scenario):
    _, end = bounds(student, scenario)
    result = edit(student, scenario, 'ADD', end-timedelta(minutes=30), end+timedelta(minutes=30))
    assert result['added_minutes'] == 30
    assert result['capacity']['total_available_minutes'] == 210


def test_remove_middle(student, scenario):
    start, _ = bounds(student, scenario)
    result = edit(student, scenario, 'REMOVE', start+timedelta(hours=1), start+timedelta(hours=2))
    assert result['removed_minutes'] == 60
    assert len(result['effective_intervals']) == 2
    assert result['capacity']['total_available_minutes'] == 120


def test_remove_all(student, scenario):
    start, end = bounds(student, scenario)
    result = edit(student, scenario, 'REMOVE', start, end)
    assert result['capacity']['total_available_minutes'] == 0
    assert result['effective_intervals'] == ()


def test_baseline_ignores_changes(student, scenario):
    set_allocation(student['user_id'], scenario, 70)
    start, end = bounds(student, scenario)
    edit(student, scenario, 'REMOVE', start, end)
    result = build_scenario_capacity(capture(student, scenario), apply_adjustments=False)
    assert result['capacity']['normal_minutes'] == 180


def test_expired_adjustment(student, scenario):
    start, end = bounds(student, scenario)
    edit(student, scenario, 'REMOVE', start, end)
    snapshot = replace(capture(student, scenario), captured_at_utc=start+timedelta(minutes=1))
    with pytest.raises(ValueError, match='expired'):
        build_scenario_capacity(snapshot)


def test_lock_conflict(student, scenario):
    snapshot = capture(student, scenario)
    block = next(b for b in snapshot.approved_blocks if b['block_kind']=='STUDY')
    lock_schedule_block(student['user_id'], block['approved_block_id'])
    with pytest.raises(ValueError, match='student lock'):
        edit(student, scenario, 'REMOVE', block['start_at_utc'], block['end_at_utc'])


def test_no_real_changes(student, scenario):
    before = capture(student, scenario)
    events, version = get_events(student), active_version(student)
    set_allocation(student['user_id'], scenario, 70)
    start, end = bounds(student, scenario)
    edit(student, scenario, 'REMOVE', start, end)
    after = capture(student, scenario)
    assert before.availability == after.availability
    assert before.capacity_segments == after.capacity_segments
    assert before.period == after.period
    assert get_events(student) == events
    assert active_version(student) == version


def test_engine_uses_projected_capacity(student, scenario):
    start, end = bounds(student, scenario)
    edit(student, scenario, 'REMOVE', start+timedelta(minutes=30), end)
    snapshot = capture(student, scenario)
    provider = build_scenario_capacity(snapshot)['provider']
    foundation = build_scenario_foundation(snapshot, provider)
    schedule = ContinuousSchedulingEngine(foundation, provider).generate()
    assert 0 < schedule.total_focus_minutes <= 30
    assert schedule.remaining_minutes[student['task_id']] > 0
