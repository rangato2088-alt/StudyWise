import pytest
from dataclasses import replace
from datetime import timedelta
from test_what_if_snapshot import app, students, browser_student, student, scenario, capture
from test_what_if_foundation import provider, build
from app.services.what_if_adjustment_service import add_hypothetical_task, set_task_workload
from app.services.what_if_snapshot_service import freeze
from app.services.what_if_foundation_service import build_scenario_foundation
from app.services.schedule_persistence_service import execute
from app.algorithms.continuous_scheduling_engine import ContinuousSchedulingEngine


def add(student, scenario, minutes=30, **kwargs):
    return add_hypothetical_task(student['user_id'], scenario, 'New assignment',
                                 1, 4, 3, minutes, **kwargs)


def test_hypothetical_workload(student, scenario):
    source = add(student, scenario)
    snapshot = capture(student, scenario)
    result = build(snapshot)
    key = 2**64 + source
    assert result['hypothetical_task_ids'][key] == source
    assert result['total_remaining_focus_minutes'] == 90
    assert result['units'][key].remaining_focus_minutes == 30
    assert result['parents'][key].title == 'New assignment'
    assert key in result['ready_task_ids']
    assert key in result['priority_evaluations']
    assert key not in snapshot.units


def test_baseline_excludes_hypothetical(student, scenario):
    add(student, scenario)
    result = build(capture(student, scenario), apply_hypothetical=False)
    assert result['total_remaining_focus_minutes'] == 60
    assert not result['hypothetical_task_ids']


def test_multiple_hypothetical_tasks(student, scenario):
    a = add(student, scenario)
    b = add(student, scenario, 40)
    result = build(capture(student, scenario))
    assert set(result['hypothetical_task_ids'].values()) == {a,b}
    assert result['total_remaining_focus_minutes'] == 130
    assert len(result['units']) == 3


def test_deadline_index(student, scenario):
    snapshot = capture(student, scenario)
    deadline = snapshot.captured_at_utc - timedelta(days=1)
    source = add(student, scenario, deadline_at_utc=deadline)
    result = build(capture(student, scenario))
    assert 2**64 + source in result['overdue_task_ids']


def test_combined_workload(student, scenario):
    add(student, scenario, 30)
    set_task_workload(student['user_id'], scenario, student['task_id'], 120)
    assert build(capture(student, scenario))['total_remaining_focus_minutes'] == 150


def test_schedule_hypothetical(student, scenario):
    source = add(student, scenario)
    snapshot = capture(student, scenario)
    capacity = provider(snapshot)
    result = ContinuousSchedulingEngine(build_scenario_foundation(snapshot, capacity), capacity).generate()
    key = 2**64 + source
    assert sum(b.minutes for b in result.blocks if b.kind == 'STUDY' and b.task_id == key) == 30
    assert result.remaining_minutes[key] == 0
    assert result.total_focus_minutes == 90


def test_unsplittable_hypothetical(student, scenario):
    source = add(student, scenario, 300, splitting_allowed=False)
    snapshot = capture(student, scenario)
    capacity = provider(snapshot)
    result = ContinuousSchedulingEngine(build_scenario_foundation(snapshot, capacity), capacity).generate()
    assert result.remaining_minutes[2**64 + source] == 300


def test_no_real_task_created(student, scenario):
    def count():
        return execute('SELECT COUNT(*) FROM main_tasks WHERE user_id=:id', {'id':student['user_id']}).scalar_one()
    before = count()
    add(student, scenario)
    build(capture(student, scenario))
    assert count() == before


def test_duplicate_hypothetical_rejected(student, scenario):
    add(student, scenario)
    snapshot = capture(student, scenario)
    rows = snapshot.adjustments['hypothetical_tasks']
    modified = replace(snapshot, adjustments=freeze({**snapshot.adjustments, 'hypothetical_tasks': rows + rows}))
    with pytest.raises(ValueError, match='Duplicate hypothetical'):
        build(modified)


def test_invalid_hypothetical_minutes(student, scenario):
    add(student, scenario)
    snapshot = capture(student, scenario)
    row = dict(snapshot.adjustments['hypothetical_tasks'][0])
    row['estimated_focus_minutes'] = 0
    modified = replace(snapshot, adjustments=freeze({**snapshot.adjustments, 'hypothetical_tasks':[row]}))
    with pytest.raises(ValueError, match='Invalid hypothetical workload'):
        build(modified)
