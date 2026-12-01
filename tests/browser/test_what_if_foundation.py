import pytest
from dataclasses import replace, FrozenInstanceError
from test_what_if_snapshot import app, students, browser_student, student, scenario, capture
from test_dependency_service import make_task
from app.extensions import db
from app.services.schedule_persistence_service import execute
from app.services.dependency_service import create_dependency
from app.services.what_if_adjustment_service import set_task_workload
from app.services.what_if_snapshot_service import freeze
from app.services.what_if_foundation_service import build_scenario_foundation
from app.services.focus_capacity_service import DeadlineFocusCapacityProvider
from app.algorithms.focus_capacity import FocusCapacityCalculator
from app.algorithms.continuous_scheduling_engine import ContinuousSchedulingEngine


def provider(snapshot):
    return DeadlineFocusCapacityProvider(
        [(r['start_at_utc'], r['end_at_utc']) for r in snapshot.availability],
        snapshot.period['allocation_percent'],
        FocusCapacityCalculator.get_pattern(snapshot.preferences['study_style']),
        now=snapshot.captured_at_utc)


def build(snapshot, **kwargs):
    return build_scenario_foundation(snapshot, provider(snapshot), **kwargs)


def adjusted(student, scenario, minutes):
    set_task_workload(student['user_id'], scenario, student['task_id'], minutes)
    return capture(student, scenario)


def test_baseline(student, scenario):
    snapshot = capture(student, scenario)
    result = build(snapshot)
    assert result['total_remaining_focus_minutes'] == 60
    assert result['period_id'] == snapshot.period_id
    assert result['input_revision'] == snapshot.input_revision


@pytest.mark.parametrize('minutes', [30, 120, 180])
def test_adjusted_workload(student, scenario, minutes):
    snapshot = adjusted(student, scenario, minutes)
    result = build(snapshot)
    assert result['units'][student['task_id']].remaining_focus_minutes == minutes
    assert result['total_remaining_focus_minutes'] == minutes
    assert snapshot.total_remaining_focus_minutes == 60


def test_baseline_ignores_adjustment(student, scenario):
    snapshot = adjusted(student, scenario, 120)
    assert build(snapshot, apply_workload=False)['total_remaining_focus_minutes'] == 60


def test_records_immutable(student, scenario):
    result = build(capture(student, scenario))
    unit = result['units'][student['task_id']]
    with pytest.raises(FrozenInstanceError):
        unit.remaining_focus_minutes = 999
    with pytest.raises(TypeError):
        unit.values['remaining_focus_minutes'] = 999


def test_independent_graph(student, scenario):
    _, other = make_task(student['user_id'], 'Simulation dependent')
    create_dependency(student['user_id'], student['task_id'], other)
    snapshot = capture(student, scenario)
    first, second = build(snapshot), build(snapshot)
    assert first['graph'] is not second['graph']
    assert first['graph'].has_dependency(student['task_id'], other)
    assert other in first['blocked_task_ids']


def test_stale_completed_adjustment(student, scenario):
    adjusted(student, scenario, 120)
    execute("""UPDATE executable_tasks SET progress_state='COMPLETED',
        remaining_focus_minutes=0, completed_at_utc=UTC_TIMESTAMP(3)
        WHERE task_id=:id""", {'id': student['task_id']})
    db.session.commit()
    with pytest.raises(ValueError, match='completed or unavailable'):
        build(capture(student, scenario))


def test_missing_task_rejected(student, scenario):
    snapshot = adjusted(student, scenario, 120)
    modified = replace(snapshot, units=freeze({}))
    with pytest.raises(ValueError, match='completed or unavailable'):
        build(modified)


def test_engine_consumes_simulated_workload(student, scenario):
    snapshot = adjusted(student, scenario, 180)
    capacity = provider(snapshot)
    foundation = build_scenario_foundation(snapshot, capacity)
    db.session.remove()
    result = ContinuousSchedulingEngine(foundation, capacity).generate()
    assert result.total_focus_minutes > 60
    assert result.total_focus_minutes + result.remaining_minutes[student['task_id']] == 180
    assert result.remaining_minutes[student['task_id']] > 0
    assert execute('SELECT remaining_focus_minutes FROM executable_tasks WHERE task_id=:id',
                   {'id': student['task_id']}).scalar_one() == 60
