from dataclasses import replace
from datetime import timedelta
import pytest
from test_what_if_snapshot import app, students, browser_student, student, scenario, capture
from test_what_if_adjustments import study_block
from test_recovery_approval_service import active_version, get_events
from app.services.what_if_snapshot_service import freeze
from app.services.what_if_adjustment_service import add_missed_block, add_availability_adjustment
from app.services.what_if_capacity_service import build_scenario_capacity
from app.services.what_if_foundation_service import build_scenario_foundation
from app.services.schedule_persistence_service import execute
from app.algorithms.continuous_scheduling_engine import ContinuousSchedulingEngine


def selected(student, scenario):
    b = study_block(student)
    add_missed_block(student['user_id'], scenario, b['approved_block_id'])
    return b, capture(student, scenario)


def test_missed_reduces_capacity(student, scenario):
    b, s = selected(student, scenario)
    r = build_scenario_capacity(s)
    assert r['missed_removed_minutes'] == 25
    assert r['capacity']['total_available_minutes'] == 155
    assert r['baseline_capacity']['total_available_minutes'] == 180


def test_baseline_ignores_missed(student, scenario):
    _, s = selected(student, scenario)
    r = build_scenario_capacity(s, apply_adjustments=False)
    assert r['missed_intervals'] == ()
    assert r['capacity']['total_available_minutes'] == 180


def test_no_double_count(student, scenario):
    b, _ = selected(student, scenario)
    add_availability_adjustment(student['user_id'], scenario, 'REMOVE', b['start_at_utc'], b['end_at_utc'])
    r = build_scenario_capacity(capture(student, scenario))
    assert r['removed_minutes'] == 25
    assert r['missed_removed_minutes'] == 0


def test_workload_not_increased(student, scenario):
    _, s = selected(student, scenario)
    f = build_scenario_foundation(s, build_scenario_capacity(s)['provider'])
    assert f['total_remaining_focus_minutes'] == 60


def test_engine_avoids_missed_time(student, scenario):
    b, s = selected(student, scenario)
    p = build_scenario_capacity(s)['provider']
    f = build_scenario_foundation(s, p)
    result = ContinuousSchedulingEngine(f, p).generate()
    assert result.total_focus_minutes == 60
    assert all(x.end <= b['start_at_utc'] or x.start >= b['end_at_utc'] for x in result.blocks)


@pytest.mark.parametrize('field,value', [('is_locked',True), ('has_activity',True), ('block_kind','BREAK')])
def test_invalid_selected_block(student, scenario, field, value):
    b, s = selected(student, scenario)
    blocks = freeze([dict(x, **{field:value}) if x['approved_block_id']==b['approved_block_id'] else x for x in s.approved_blocks])
    with pytest.raises(ValueError):
        build_scenario_capacity(replace(s, approved_blocks=blocks))


def test_elapsed_selection(student, scenario):
    b, s = selected(student, scenario)
    with pytest.raises(ValueError, match='elapsed'):
        build_scenario_capacity(replace(s, captured_at_utc=b['start_at_utc']))


def test_missing_selection(student, scenario):
    b, s = selected(student, scenario)
    with pytest.raises(ValueError, match='Missing'):
        build_scenario_capacity(replace(s, approved_blocks=tuple(x for x in s.approved_blocks if x['approved_block_id']!=b['approved_block_id'])))


def test_database_isolation(student, scenario):
    before = capture(student, scenario)
    events = get_events(student)
    version = active_version(student)
    def count():
        return execute('SELECT COUNT(*) FROM work_sessions WHERE task_id=:id', {'id':student['task_id']}).scalar_one()
    sessions = count()
    _, s = selected(student, scenario)
    build_scenario_capacity(s)
    after = capture(student, scenario)
    assert after.units == before.units
    assert after.approved_blocks == before.approved_blocks
    assert after.availability == before.availability
    assert after.capacity_segments == before.capacity_segments
    assert get_events(student) == events
    assert active_version(student) == version
    assert count() == sessions
