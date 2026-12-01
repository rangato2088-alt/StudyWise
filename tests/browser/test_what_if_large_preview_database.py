"""MySQL integration regression: large preview round trip with fixture-owned data.
The comparison is synthetic to isolate storage size from scheduling behaviour.
Run after migrate_what_if_summary.py.
"""
from datetime import timedelta
from test_what_if_persistence import app, students, browser_student, student, scenario
from test_what_if_scenario_management import revision
from test_recovery_approval_service import active_version, get_events
from app.services.schedule_persistence_service import execute
from app.services import what_if_persistence_service as service


def test_large_preview_mysql_round_trip(student, scenario, monkeypatch):
    before = (revision(student), active_version(student), get_events(student))
    original = service.compare_snapshot
    def large_comparison(snapshot):
        result = original(snapshot)
        start = snapshot.captured_at_utc + timedelta(days=1)
        rows = [dict(kind='STUDY', task_id=student['task_id'], title='Synthetic storage test',
            hypothetical_task_id=None, start_at_utc=start+timedelta(minutes=30*i),
            end_at_utc=start+timedelta(minutes=30*i+25), duration_minutes=25,
            projected_capacity_kind='NORMAL', locked=False) for i in range(150)]
        result['baseline']['sessions'] = rows
        result['simulated']['sessions'] = rows
        result['baseline_changes'] = [dict(kind='KEEP', before=r, after=r) for r in rows]
        return result
    monkeypatch.setattr(service, 'compare_snapshot', large_comparison)
    pid = service.save_scenario_preview(student['user_id'], scenario)
    size = execute('SELECT OCTET_LENGTH(summary) FROM schedule_proposals WHERE proposal_id=:id', {'id':pid}).scalar_one()
    assert size > 65_535
    saved = service.get_scenario_preview(student['user_id'], pid)
    assert saved['summary']['workflow'] == 'WHAT_IF_PROJECTED_V1'
    assert len(saved['summary']['comparison']['simulated']['sessions']) == 150
    assert not saved['is_stale']
    assert (revision(student), active_version(student), get_events(student)) == before
