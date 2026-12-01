"""Persist projected comparisons, never real calendar blocks."""
import json
import hashlib
from datetime import date, datetime, time
from collections.abc import Mapping
from app.extensions import db
from app.services.schedule_persistence_service import execute, utc_now
from app.services.what_if_snapshot_service import load_locked_snapshot
from app.services.what_if_comparison_service import compare_snapshot
from app.services.what_if_scenario_service import invalidate_scenario_previews, lock_owned_scenario


def encode(value):
    if isinstance(value, Mapping):
        return {str(k): encode(v) for k,v in value.items()}
    if isinstance(value, (tuple,list)):
        return [encode(v) for v in value]
    if isinstance(value, (date,datetime,time)):
        return value.isoformat()
    return value


def fingerprint(snapshot):
    payload = [getattr(snapshot,k) for k in ('period','preferences','parents','units','dependencies','availability','adjustments','active_version','approved_blocks','capacity_segments','pending_activity_count')]
    return hashlib.sha256(json.dumps(encode(payload),sort_keys=True,ensure_ascii=True).encode()).hexdigest()


def save_scenario_preview(user_id, scenario_id):
    try:
        snapshot = load_locked_snapshot(user_id, scenario_id)
        comparison = compare_snapshot(snapshot)
        summary = {'workflow':'WHAT_IF_PROJECTED_V1','input_fingerprint':fingerprint(snapshot),'comparison':encode(comparison)}
        payload = json.dumps(summary,ensure_ascii=True,separators=(',',':'))
        if len(payload.encode('utf-8')) > 65535:
            raise ValueError('Simulation is too large to save. Reduce scenario scope.')
        now = snapshot.captured_at_utc
        invalidate_scenario_previews(scenario_id,snapshot.period_id,now)
        inserted = execute('''INSERT INTO schedule_proposals
            (period_id,scenario_id,source_input_revision,proposal_reason,proposal_status,summary,created_at_utc)
            VALUES (:period,:scenario,:revision,'WHAT_IF','READY',:summary,:now)''',
            {'period':snapshot.period_id,'scenario':scenario_id,'revision':snapshot.input_revision,'summary':payload,'now':now})
        pid = inserted.lastrowid
        execute("UPDATE what_if_scenarios SET scenario_status='PREVIEWED', updated_at_utc=:now WHERE scenario_id=:scenario",{'now':now,'scenario':scenario_id})
        db.session.commit()
        return pid
    except Exception:
        db.session.rollback()
        raise


def get_scenario_preview(user_id, proposal_id):
    """Standalone read; releases locks by rollback. No pending writes allowed."""
    try:
        row = execute('''SELECT sp.*, pp.input_revision AS current_revision, pp.period_status, ws.scenario_status
            FROM schedule_proposals sp JOIN planning_periods pp ON pp.period_id=sp.period_id
            JOIN what_if_scenarios ws ON ws.scenario_id=sp.scenario_id AND ws.period_id=sp.period_id
            WHERE sp.proposal_id=:id AND pp.user_id=:user AND sp.proposal_reason='WHAT_IF' ''',{'id':proposal_id,'user':user_id}).mappings().one_or_none()
        if row is None:
            return None
        result = dict(row)
        summary = json.loads(row['summary'] or '{}')
        if summary.get('workflow') != 'WHAT_IF_PROJECTED_V1':
            raise ValueError('Unsupported scenario preview.')
        result['summary'] = summary
        reasons = []
        if row['proposal_status'] != 'READY' or row['scenario_status'] != 'PREVIEWED':
            reasons.append('NOT_CURRENT_PREVIEW')
        if row['source_input_revision'] != row['current_revision']:
            reasons.append('ACADEMIC_INPUT_CHANGED')
        if row['period_status'] == 'CLOSED':
            reasons.append('PERIOD_CLOSED')
        if not reasons:
            snapshot = load_locked_snapshot(user_id,row['scenario_id'])
            # Re-read proposal status under the student lock.
            status = execute('SELECT proposal_status FROM schedule_proposals WHERE proposal_id=:id FOR UPDATE',{'id':proposal_id}).scalar_one()
            if status != 'READY' or snapshot.scenario['scenario_status'] != 'PREVIEWED':
                reasons.append('NOT_CURRENT_PREVIEW')
            if fingerprint(snapshot) != summary['input_fingerprint']:
                reasons.append('SNAPSHOT_CHANGED')
            now = snapshot.captured_at_utc.isoformat()
            comparison = summary['comparison']
            if any(s['start_at_utc'] <= now for s in comparison['simulated']['sessions']):
                reasons.append('PLACEMENT_ELAPSED')
            if any(a['start_at_utc'] <= snapshot.captured_at_utc for a in snapshot.adjustments['availability']):
                reasons.append('ADJUSTMENT_ELAPSED')
        result['stale_reasons'] = reasons
        result['is_stale'] = bool(reasons)
        return result
    finally:
        db.session.rollback()
