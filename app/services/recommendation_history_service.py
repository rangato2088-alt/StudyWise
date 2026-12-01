"""Internal, read-only evidence collector. Never expose directly to clients.
Caller supplies authenticated owner ID and owns transaction lifecycle.
Paid access is enforced by the public controller (next implementation step).
"""
from datetime import timezone
from zoneinfo import ZoneInfo
from app.services.schedule_persistence_service import execute, utc_now


def collect_verified_history(user_id):
    """Return current verified evidence, not historical versions of corrected logs."""
    if type(user_id) is not int or user_id <= 0:
        raise ValueError('Invalid student identifier.')
    now = utc_now()
    params = {'uid': user_id, 'now': now}
    owner = execute('''SELECT u.user_id, p.timezone_name,
        (SELECT c.consent_granted FROM personalization_consents c
         WHERE c.user_id=u.user_id AND c.decided_at_utc<=:now
         ORDER BY c.decided_at_utc DESC,c.consent_id DESC LIMIT 1) AS consent
        FROM users u JOIN user_preferences p ON p.user_id=u.user_id
        WHERE u.user_id=:uid AND u.account_status='ACTIVE' ''', params).mappings().one_or_none()
    if owner is None or not owner['consent']:
        raise ValueError('Active personalisation consent is required.')
    zone = ZoneInfo(owner['timezone_name'])
    today = now.replace(tzinfo=timezone.utc).astimezone(zone).date()
    sessions = execute('''SELECT wl.work_log_id, ws.session_id, ws.task_id,
        ws.opened_at_utc, ws.closed_at_utc, ws.approved_block_id,
        wl.actual_study_minutes, wl.actual_break_minutes, wl.outcome,
        wl.remaining_work_minutes_after, wl.updated_at_utc,
        mt.main_task_id, mt.subject_id, et.unit_kind, et.difficulty,
        COALESCE(et.task_type_id,mt.task_type_id) AS task_type_id,
        CASE WHEN et.task_type_id IS NULL THEN mt.other_task_type_name
             ELSE et.other_task_type_name END AS other_task_type_name,
        ab.start_at_utc AS planned_start_at_utc, ab.end_at_utc AS planned_end_at_utc,
        ab.original_capacity_kind, av.period_id
        FROM work_logs wl JOIN work_sessions ws ON ws.session_id=wl.session_id
        JOIN executable_tasks et ON et.task_id=ws.task_id
        JOIN main_tasks mt ON mt.main_task_id=et.main_task_id
        LEFT JOIN approved_schedule_blocks ab ON ab.approved_block_id=ws.approved_block_id
        LEFT JOIN approved_schedule_versions av ON av.version_id=ab.version_id
        LEFT JOIN planning_periods pp ON pp.period_id=av.period_id
        WHERE mt.user_id=:uid AND mt.deleted_at_utc IS NULL
        AND ws.session_state='FINALIZED' AND wl.verification_state='VERIFIED'
        AND wl.outcome IN ('COMPLETED','PARTIAL','NOT_COMPLETED')
        AND ws.closed_at_utc<=:now AND ws.closed_at_utc>ws.opened_at_utc
        AND wl.updated_at_utc<=:now AND wl.actual_study_minutes>0
        AND (ws.approved_block_id IS NULL OR (pp.user_id=:uid AND ab.task_id=ws.task_id AND ab.block_kind='STUDY'))
        AND NOT EXISTS (SELECT 1 FROM timer_events te WHERE te.session_id=ws.session_id AND te.event_state='NEEDS_REVIEW')
        ORDER BY ws.opened_at_utc,ws.session_id''', params).mappings().all()
    evidence = []
    for record in sessions:
        row = dict(record)
        local_start = row['opened_at_utc'].replace(tzinfo=timezone.utc).astimezone(zone)
        row['local_start_date'] = local_start.date()
        row['local_start_hour'] = local_start.hour
        evidence.append(row)
    tasks = execute('''SELECT et.task_id,mt.main_task_id,mt.subject_id,et.unit_kind,
        et.difficulty,et.progress_state,et.remaining_focus_minutes,et.splitting_allowed,
        et.created_at_utc,et.completed_at_utc,mt.deadline_at_utc,mt.importance,
        COALESCE(et.task_type_id,mt.task_type_id) AS task_type_id,
        CASE WHEN et.task_type_id IS NULL THEN mt.other_task_type_name
             ELSE et.other_task_type_name END AS other_task_type_name
        FROM executable_tasks et JOIN main_tasks mt ON mt.main_task_id=et.main_task_id
        WHERE mt.user_id=:uid AND mt.deleted_at_utc IS NULL AND et.created_at_utc<=:now
        ORDER BY et.task_id''', params).mappings().all()
    periods = execute('''SELECT pr.review_id,pp.period_id,pp.start_date,pp.end_date,
        pp.allocation_percent,pr.created_at_utc AS reviewed_at_utc
        FROM period_reviews pr JOIN planning_periods pp ON pp.period_id=pr.period_id
        WHERE pp.user_id=:uid AND pp.period_status='CLOSED'
        AND pp.end_date<:today AND pr.created_at_utc<=:now
        ORDER BY pp.start_date,pp.period_id''', {**params,'today':today}).mappings().all()
    dates = tuple(sorted({row['local_start_date'] for row in evidence}))
    return {'user_id':user_id,'as_of_utc':now,'timezone_name':str(zone),
        'history_start_date':dates[0] if dates else None,'history_end_date':today,
        'active_dates':dates,'verified_session_count':len(evidence),
        'sessions':tuple(evidence),'tasks':tuple(dict(row) for row in tasks),
        'completed_periods':tuple(dict(row) for row in periods)}
