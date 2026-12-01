"""Recommendation-specific candidate guard. No writes or client-supplied evidence."""
from collections import defaultdict
from datetime import time, timedelta, timezone
from zoneinfo import ZoneInfo


def local_time_value(value):
    """MySQL TIME may be returned by PyMySQL as timedelta or time."""
    if isinstance(value, time) and value.tzinfo is None:
        return value
    if isinstance(value, timedelta) and timedelta() <= value < timedelta(days=1):
        return (time(value.seconds // 3600, value.seconds % 3600 // 60,
                     value.seconds % 60, value.microseconds))
    raise ValueError('Invalid saved local study time.')


def window_signature(start, end, zone):
    if start.tzinfo is not None or end.tzinfo is not None or start >= end:
        raise ValueError('Invalid UTC study window.')
    a = start.replace(tzinfo=timezone.utc).astimezone(zone)
    b = end.replace(tzinfo=timezone.utc).astimezone(zone)
    if a.date() != b.date() or a.utcoffset() != b.utcoffset() or a.time() >= b.time():
        raise ValueError('Study window crosses an unsupported local boundary.')
    return a.isoweekday(), a.time(), b.time()


def validate_placement(old, new, *, target_task=None, latest_start=None,
                       preferred_tasks=(), preferred_window=None):
    """Study intervals (task_id, naive UTC start, end); require real improvement.

    Existing pending-task allocation cannot decrease or finish later. The engine
    separately validates locks, prerequisite order, study patterns and deadlines.
    """
    def grouped(rows):
        by_task = defaultdict(list)
        for tid, a, b in rows:
            if tid is None or a >= b or (b-a).total_seconds() % 60:
                raise ValueError('Invalid study placement.')
            by_task[tid].append((a,b))
        return by_task
    before, after = grouped(old), grouped(new)
    def total(rows):
        return sum((b-a).total_seconds() for a,b in rows)
    for tid, rows in before.items():
        candidate = after.get(tid, ())
        if not candidate or total(candidate) < total(rows):
            raise ValueError('Recommendation would reduce existing task allocation.')
        if max(b for a,b in candidate) > max(b for a,b in rows):
            raise ValueError('Recommendation would delay an existing task finish.')
    if target_task is not None:
        if latest_start is None or target_task not in before or target_task not in after:
            raise ValueError('Earlier-start target is not scheduled.')
        old_start = min(a for a,b in before[target_task])
        new_start = min(a for a,b in after[target_task])
        if not new_start <= latest_start < old_start:
            raise ValueError('Projected calendar does not achieve the earlier start.')
    else:
        if not preferred_tasks or preferred_window is None:
            raise ValueError('Missing comparable work-time target.')
        left,right = preferred_window
        if left >= right:
            raise ValueError('Invalid preferred study window.')
        def inside(rows):
            return sum(max(0,(min(right,b)-max(left,a)).total_seconds())
                       for tid,a,b in rows if tid in preferred_tasks)
        if inside(new) - inside(old) < 25*60:
            raise ValueError('Projected calendar does not add 25 comparable focus minutes in the suggested window.')


def validate_risk_comparison(comparison):
    before = comparison['baseline']['risks']
    after = comparison['simulated']['risks']
    if set(before) != set(after):
        raise ValueError('Recommendation changed the academic task set.')
    for tid, old in before.items():
        new = after[tid]
        if new['unallocated_minutes'] > old['unallocated_minutes']:
            raise ValueError('Recommendation would increase unallocated workload.')
        if new['state'] not in (old['state'], 'ON_TRACK'):
            raise ValueError('Recommendation would change or worsen deadline risk.')


def validate_clean_snapshot(snap, user_id):
    if snap.user_id != user_id:
        raise PermissionError('Snapshot owner mismatch.')
    if snap.active_version is None or snap.pending_activity_count:
        raise ValueError('Active calendar and resolved study activity required.')
    if any(snap.adjustments.values()):
        raise ValueError('Unexpected scenario adjustments in placement recommendation.')


def validate_evidence(candidate, saved):
    if not candidate or not saved or set(candidate['work_log_ids']) != set(saved):
        raise ValueError('Recommendation evidence changed; dismiss and regenerate.')


def build_placement_guard(user_id, rid, snap, kind):
    """Re-derive recommendation from owned history at preview AND approval.

    Returns an internal candidate validator (not a saved or client-provided
    constraint). The current engine explores its existing six strategies;
    an infeasible target produces no applicable preview.
    """
    from app.services.recommendation_batch_service import require_access
    from app.services.recommendation_review_service import owned
    from app.services.recommendation_access_service import collect_authorized_history
    from app.services.recommendation_earlier_start_service import analyze_earlier_start
    from app.services.recommendation_work_time_service import analyze_work_time
    from app.services.recommendation_readiness_service import comparable_key
    from app.services.schedule_persistence_service import execute
    from app.services.what_if_capacity_application_service import (
        build_capacity_application_plan, validate_planned_placements)
    validate_clean_snapshot(snap, user_id)
    require_access(user_id)
    rec = owned(user_id, rid, locked=True)
    if rec is None:
        raise LookupError('Recommendation not found.')
    if rec['recommendation_type'] != kind or rec['recommendation_state'] not in ('PENDING','PREVIEWED'):
        raise ValueError('Recommendation is unavailable.')
    authorized = collect_authorized_history(user_id)
    history = authorized['history']
    if history['user_id'] != user_id or not authorized['access']['allowed']:
        raise PermissionError('Access denied.')
    if history['timezone_name'] != snap.preferences['timezone_name']:
        raise ValueError('Study timezone changed; regenerate recommendation.')
    now = max(history['as_of_utc'], snap.captured_at_utc)
    availability = tuple((r['start_at_utc'],r['end_at_utc']) for r in snap.availability
                         if r['end_at_utc'] > now)
    pending = {tid for tid,u in snap.units.items() if u['progress_state'] != 'COMPLETED'
               and u['remaining_focus_minutes'] > 0}
    old = tuple((r['task_id'], r['start_at_utc'], r['end_at_utc']) for r in snap.approved_blocks
                if r['block_kind']=='STUDY' and r['start_at_utc']>now and r['task_id'] in pending)
    starts = {}
    for tid,a,b in old:
        starts[tid] = min(starts.get(tid,a),a)
    evidence = execute('SELECT work_log_id FROM recommendation_work_log_evidence WHERE recommendation_id=:rid',
                       {'rid':rid}).scalars().all()
    if kind == 'EARLIER_START':
        detail = execute('SELECT task_id,proposed_start_at_utc FROM recommendation_earlier_start_changes WHERE recommendation_id=:rid',
                         {'rid':rid}).mappings().one()
        tid, target = detail['task_id'], detail['proposed_start_at_utc']
        candidate = next((c for c in analyze_earlier_start(history, starts, availability)
                          if c['task_id']==tid and c['proposed_start_at_utc']==target), None)
        validate_evidence(candidate, evidence)
        if tid not in pending or not now < target < starts.get(tid,now):
            raise ValueError('Earlier-start target has expired or changed.')
        goal = dict(target_task=tid, latest_start=target)
    elif kind == 'WORK_TIME':
        saved = execute('SELECT iso_weekday,start_local_time,end_local_time,supporting_session_count FROM recommendation_work_time_windows WHERE recommendation_id=:rid',
                        {'rid':rid}).mappings().all()
        candidate = analyze_work_time(history, availability)
        validate_evidence(candidate, evidence)
        a,b = candidate['start_at_utc'],candidate['end_at_utc']
        signature = window_signature(a,b,ZoneInfo(history['timezone_name']))
        if (len(saved)!=1 or signature != (saved[0]['iso_weekday'],local_time_value(saved[0]['start_local_time']),
                local_time_value(saved[0]['end_local_time'])) or saved[0]['supporting_session_count']!=candidate['preferred_count']
                or a < now):
            raise ValueError('Preferred study window changed; dismiss and regenerate.')
        comparable = {t['task_id'] for t in history['tasks'] if t['task_id'] in pending
                      and comparable_key(t)==candidate['comparable_key']}
        goal = dict(preferred_tasks=comparable, preferred_window=(a,b))
    else:
        raise ValueError('Unsupported placement recommendation.')
    plan = build_capacity_application_plan(snap)
    if plan.requires_repreview or plan.allocation_changed or plan.requires_availability_consent:
        raise ValueError('Capacity reconciliation is required before this recommendation can be applied.')
    def guard(result):
        blocks = result.schedule.blocks
        new = tuple((b.task_id,b.start,b.end) for b in blocks if b.kind=='STUDY')
        validate_placement(old,new,**goal)
        if tuple(b for b,k in result.block_provenance) != tuple(blocks):
            raise ValueError('Placement provenance mismatch.')
        sessions = tuple(dict(kind=b.kind,start_at_utc=b.start,end_at_utc=b.end,
                              projected_capacity_kind=k) for b,k in result.block_provenance)
        validate_planned_placements(plan,sessions,now)
    return guard
