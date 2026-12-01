"""Regression tests for the old 65,535-byte What-if result limit."""
import json
from datetime import datetime, timedelta
from types import SimpleNamespace
import pytest
from app.services import what_if_persistence_service as service


def comparison_payload(count):
    start = datetime(2026, 12, 1, 8)
    sessions = [dict(kind='STUDY', task_id=i+1, title='Academic task ' + str(i),
        hypothetical_task_id=None, start_at_utc=start+timedelta(minutes=30*i),
        end_at_utc=start+timedelta(minutes=30*i+25), duration_minutes=25,
        projected_capacity_kind='NORMAL', locked=False) for i in range(count)]
    return service.encode(dict(workflow='WHAT_IF_PROJECTED_V1', input_fingerprint='example',
        comparison=dict(baseline=dict(sessions=sessions), simulated=dict(sessions=sessions),
        approved_future_blocks=sessions, calendar_changes=[dict(kind='KEEP',before=s,after=s) for s in sessions],
        baseline_changes=[dict(kind='KEEP',before=s,after=s) for s in sessions])))


def mock_limits(monkeypatch, capacity, packet=64*1024*1024):
    def execute(sql):
        if 'information_schema.COLUMNS' in sql:
            return SimpleNamespace(scalar_one_or_none=lambda: capacity)
        if 'max_allowed_packet' in sql:
            return SimpleNamespace(scalar_one=lambda: packet)
        pytest.fail('Unexpected database operation: '+sql)
    monkeypatch.setattr(service, 'execute', execute)


def test_small_preview_unchanged(monkeypatch):
    monkeypatch.setattr(service, 'execute', lambda *a: pytest.fail('Small result should not need database metadata'))
    summary = comparison_payload(1)
    assert json.loads(service.serialize_preview(summary)) == summary


def test_large_preview_round_trip(monkeypatch):
    mock_limits(monkeypatch, 16_777_215)
    summary = comparison_payload(100)
    payload = service.serialize_preview(summary)
    assert len(payload.encode('utf-8')) > 65_535
    assert json.loads(payload) == summary
    assert len(json.loads(payload)['comparison']['simulated']['sessions']) == 100


def test_old_schema_reports_migration(monkeypatch):
    mock_limits(monkeypatch, 65_535)
    with pytest.raises(ValueError, match='migrate_what_if_summary.py'):
        service.serialize_preview(comparison_payload(100))


def test_small_packet_reports_configuration(monkeypatch):
    mock_limits(monkeypatch, 16_777_215, packet=65_536)
    with pytest.raises(ValueError, match='max_allowed_packet'):
        service.serialize_preview(comparison_payload(100))


def test_oversize_preview_rejected(monkeypatch):
    monkeypatch.setattr(service, 'execute', lambda *a: pytest.fail('Oversized data must not reach database'))
    with pytest.raises(ValueError, match='4 MiB'):
        service.serialize_preview({'comparison': 'x' * service.MAX_PREVIEW_BYTES})


def test_large_preview_save_keeps_all_rows_and_writes_only_scenario_metadata(monkeypatch):
    summary = comparison_payload(100)
    now = datetime(2026, 11, 30, 8)
    snapshot = SimpleNamespace(captured_at_utc=now, period_id=3, input_revision=2)
    operations = []
    session = SimpleNamespace(commit=lambda: operations.append('commit'), rollback=lambda: operations.append('rollback'))
    monkeypatch.setattr(service, 'db', SimpleNamespace(session=session))
    monkeypatch.setattr(service, 'load_locked_snapshot', lambda *args: snapshot)
    monkeypatch.setattr(service, 'fingerprint', lambda snap: 'example')
    monkeypatch.setattr(service, 'compare_snapshot', lambda snap: summary['comparison'])
    monkeypatch.setattr(service, 'invalidate_scenario_previews', lambda *args: operations.append('invalidate'))

    def execute(sql, params=None):
        if 'information_schema.COLUMNS' in sql:
            return SimpleNamespace(scalar_one_or_none=lambda: 16_777_215)
        if 'max_allowed_packet' in sql:
            return SimpleNamespace(scalar_one=lambda: 64*1024*1024)
        if 'INSERT INTO schedule_proposals' in sql:
            assert json.loads(params['summary']) == summary
            operations.append('insert preview')
            return SimpleNamespace(lastrowid=42)
        if 'UPDATE what_if_scenarios' in sql:
            operations.append('update scenario')
            return None
        pytest.fail('Unexpected write: '+sql)

    monkeypatch.setattr(service, 'execute', execute)
    assert service.save_scenario_preview(1, 2) == 42
    assert operations == ['invalidate', 'insert preview', 'update scenario', 'commit']
