"""Internal approval helpers. Caller owns transaction and must roll back on failure."""
import json
from app.services.schedule_approval_service import lock_owned_proposal, validate_ready_proposal
from app.services.what_if_snapshot_service import load_locked_snapshot
from app.services.what_if_persistence_service import fingerprint
from app.services.schedule_persistence_service import execute
from app.services.task_service import (validate_focus_minutes, validate_text, validate_rating,
    validate_subject, validate_task_type, validate_deadline, validate_splitting_allowed)


def lock_application_inputs(user_id, proposal_id):
    if type(proposal_id) is not int or proposal_id <= 0:
        raise ValueError('Invalid proposal identifier.')
    period, proposal = lock_owned_proposal(user_id, proposal_id)
    validate_ready_proposal(period, proposal)
    if proposal['proposal_reason'] != 'WHAT_IF' or proposal['scenario_id'] is None:
        raise ValueError('Not a what-if proposal.')
    snapshot = load_locked_snapshot(user_id, proposal['scenario_id'])
    summary = json.loads(proposal['summary'] or '{}')
    if (snapshot.period_id != period['period_id'] or snapshot.scenario['scenario_status'] != 'PREVIEWED'
            or summary.get('workflow') != 'WHAT_IF_PROJECTED_V1'
            or summary.get('input_fingerprint') != fingerprint(snapshot)):
        raise ValueError('Scenario preview is outdated.')
    if snapshot.pending_activity_count:
        raise ValueError('Resolve pending study activity before applying.')
    now = snapshot.captured_at_utc
    from datetime import datetime
    if any(datetime.fromisoformat(s['start_at_utc']) <= now for s in summary['comparison']['simulated']['sessions']):
        raise ValueError('Scenario placements have elapsed.')
    if any(a['start_at_utc'] <= now for a in snapshot.adjustments['availability']):
        raise ValueError('Scenario availability has elapsed.')
    return snapshot, summary


def stage_academic_adjustments(snapshot):
    """Internal helper: use only after locked preview validation and fresh simulation.

    Does not commit, roll back, change calendars, or finalize scenario status.
    Caller must invoke exactly once and finalize approval in the same transaction.
    """
    uid = snapshot.user_id
    now = snapshot.captured_at_utc
    mapping = {}
    changed = False
    for row in snapshot.adjustments['workload']:
        tid = row['task_id']
        unit = snapshot.units.get(tid)
        minutes = validate_focus_minutes(row['proposed_remaining_focus_minutes'])
        if unit is None or unit['progress_state'] == 'COMPLETED':
            raise ValueError('Adjusted task is unavailable or completed.')
        if minutes == unit['remaining_focus_minutes']:
            continue
        result = execute("""UPDATE executable_tasks et JOIN main_tasks mt ON mt.main_task_id=et.main_task_id
            SET et.remaining_focus_minutes=:minutes, et.updated_at_utc=:now
            WHERE et.task_id=:tid AND mt.user_id=:uid AND mt.deleted_at_utc IS NULL
              AND et.progress_state<>'COMPLETED' AND et.remaining_focus_minutes=:old""",
            {'minutes':minutes,'now':now,'tid':tid,'uid':uid,'old':unit['remaining_focus_minutes']})
        if result.rowcount != 1:
            raise ValueError('Academic workload changed.')
        changed = True
    for row in snapshot.adjustments['hypothetical_tasks']:
        hid = row['hypothetical_task_id']
        if row['scenario_id'] != snapshot.scenario_id or 2**64+hid in mapping:
            raise ValueError('Invalid hypothetical task.')
        category, custom = validate_task_type(row['task_type_id'], row['other_task_type_name'])
        params = {'uid':uid,'title':validate_text(row['title'],'Task title',240),
            'subject':validate_subject(uid,row['subject_id']),'category':category,'custom':custom,
            'importance':validate_rating(row['importance'],'Importance'),
            'deadline':validate_deadline(row['deadline_at_utc']),'now':now,
            'minutes':validate_focus_minutes(row['estimated_focus_minutes']),
            'difficulty':validate_rating(row['difficulty'],'Difficulty')}
        if row['splitting_allowed'] not in (0,1):
            raise ValueError('Invalid splitting preference.')
        params['splitting'] = validate_splitting_allowed(bool(row['splitting_allowed']))
        parent = execute("""INSERT INTO main_tasks
            (user_id,title,subject_id,task_type_id,other_task_type_name,task_kind,importance,deadline_at_utc,created_at_utc,updated_at_utc)
            VALUES (:uid,:title,:subject,:category,:custom,'STANDALONE',:importance,:deadline,:now,:now)""",params).lastrowid
        params['parent'] = parent
        tid = execute("""INSERT INTO executable_tasks
            (main_task_id,unit_kind,remaining_focus_minutes,difficulty,splitting_allowed,progress_state,created_at_utc,updated_at_utc)
            VALUES (:parent,'STANDALONE',:minutes,:difficulty,:splitting,'NOT_STARTED',:now,:now)""",params).lastrowid
        mapping[2**64+hid] = tid
        changed = True
    if changed:
        execute("""UPDATE planning_periods SET input_revision=input_revision+1
            WHERE user_id=:uid AND period_status IN ('DRAFT','ACTIVE')""",{'uid':uid})
    return mapping
