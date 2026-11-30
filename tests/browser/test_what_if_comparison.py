from datetime import timedelta
from test_what_if_engine import app, students, browser_student, student, scenario, capture
from test_what_if_adjustments import hypothetical, study_block
from test_recovery_approval_service import active_version, get_events
from test_what_if_scenario_management import revision
from app.services.what_if_comparison_service import generate_scenario_comparison, compare_snapshot, analyze_projection
from app.services.what_if_engine_service import simulate_snapshot
from app.services.what_if_adjustment_service import set_task_workload, set_allocation, add_missed_block, add_availability_adjustment
from app.services.schedule_lock_service import lock_schedule_block
from app.services.schedule_persistence_service import execute


def compare(student, scenario):
    return generate_scenario_comparison(student['user_id'], scenario)


def test_unchanged_scenario(student, scenario):
    r = compare(student, scenario)
    assert all(v == 0 for v in r['metric_deltas'].values())
    assert r['baseline_change_counts']['ADD'] == r['baseline_change_counts']['REMOVE'] == 0


def test_workload_delta(student, scenario):
    set_task_workload(student['user_id'], scenario, student['task_id'], 90)
    r = compare(student, scenario)
    assert r['metric_deltas']['total_remaining_focus_minutes'] == 30
    assert r['metric_deltas']['scheduled_focus_minutes'] == 30


def test_unallocated_delta(student, scenario):
    set_task_workload(student['user_id'], scenario, student['task_id'], 300)
    r = compare(student, scenario)
    assert r['metric_deltas']['unscheduled_focus_minutes'] > 0
    row = next(x for x in r['risk_changes'] if x['task_id'] == student['task_id'])
    assert row['unallocated_delta'] > 0
    assert row['after']['reason'] and row['after']['recommended_action']


def test_new_task_risk(student, scenario):
    hid = hypothetical(student, scenario)
    r = compare(student, scenario)
    row = next(x for x in r['risk_changes'] if x['after'] and x['after']['hypothetical_task_id'] == hid)
    assert row['status'] == 'NEW_TASK' and row['before'] is None
    assert row['after']['required_minutes'] == 90


def test_reserve_comparison(student, scenario):
    set_allocation(student['user_id'], scenario, 70)
    set_task_workload(student['user_id'], scenario, student['task_id'], 120)
    r = compare(student, scenario)
    assert r['metric_deltas']['reserve_minutes'] == 54
    assert r['metric_deltas']['projected_reserve_booked_minutes'] > 0


def test_missed_calendar_comparison(student, scenario):
    b = study_block(student)
    add_missed_block(student['user_id'], scenario, b['approved_block_id'])
    r = compare(student, scenario)
    assert r['metric_deltas']['total_available_minutes'] == -25
    assert r['calendar_change_counts']['REMOVE'] > 0
    assert r['calendar_change_counts']['ADD'] > 0


def test_added_availability_comparison(student, scenario):
    start = study_block(student)['start_at_utc'] + timedelta(days=1)
    add_availability_adjustment(student['user_id'], scenario, 'ADD', start, start + timedelta(hours=1))
    assert compare(student, scenario)['metric_deltas']['total_available_minutes'] == 60


def test_lock_preserved_in_comparison(student, scenario):
    b = study_block(student)
    lock_schedule_block(student['user_id'], b['approved_block_id'])
    r = compare(student, scenario)
    assert any(x['kind'] == 'KEEP' and x['before']['locked'] and x['after']['locked'] for x in r['calendar_changes'])


def test_risk_provider_isolation(student, scenario):
    set_allocation(student['user_id'], scenario, 70)
    r = simulate_snapshot(capture(student, scenario))
    provider = r['capacity']['provider']
    before = (tuple(provider.normal_windows), tuple(provider.reserve_windows), dict(provider._cache))
    analyze_projection(r)
    assert (tuple(provider.normal_windows), tuple(provider.reserve_windows), dict(provider._cache)) == before


def test_comparison_database_isolation(student, scenario):
    uid = student['user_id']
    hypothetical(student, scenario)
    def state():
        return (revision(student), active_version(student), get_events(student),
                execute('SELECT COUNT(*) FROM deadline_risk_evaluations WHERE period_id=:id', {'id': student['period_id']}).scalar_one(),
                execute('SELECT COUNT(*) FROM schedule_proposals WHERE period_id=:id', {'id': student['period_id']}).scalar_one(),
                execute('SELECT COUNT(*) FROM main_tasks WHERE user_id=:id', {'id': uid}).scalar_one())
    before = state()
    r = compare(student, scenario)
    assert r['capacity_mode'] == 'PROJECTED_ONLY'
    assert state() == before
