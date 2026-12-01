"""Duration recommendation preview and atomic application, server-owned evidence."""
import json
from app.extensions import db
from app.services.planning_period_service import lock_student
from app.services.schedule_persistence_service import execute, utc_now, lock_schedule_period
from app.services.recommendation_batch_service import require_access
from app.services.recommendation_review_service import owned
from app.services.recommendation_access_service import collect_authorized_history
from app.services.recommendation_duration_service import analyze_duration
from app.services.what_if_snapshot_service import load_locked_snapshot
from app.services.what_if_comparison_service import compare_snapshot
from app.services.what_if_persistence_service import encode, fingerprint
from app.services.what_if_application_inputs_service import lock_application_inputs
from app.services.what_if_atomic_approval_service import stage_scenario_approval
from app.services.recommendation_placement_service import build_placement_guard, validate_risk_comparison
from app.services.recommendation_split_application_service import load_split, validate_split_comparison


def matching_candidate(candidates, task_id, minutes, evidence):
    return any(c['task_id']==task_id and c['proposed_remaining_focus_minutes']==minutes
               and set(c['work_log_ids'])==set(evidence) for c in candidates)


def validate_duration(user_id, rid):
    require_access(user_id)
    row=owned(user_id,rid,locked=True)
    if row is None: raise LookupError('Recommendation not found.')
    if row['recommendation_type']!='DURATION' or row['recommendation_state'] not in ('PENDING','PREVIEWED'):
        raise ValueError('Recommendation is not available for application.')
    detail=execute('SELECT task_id,suggested_remaining_focus_minutes FROM recommendation_duration_changes WHERE recommendation_id=:rid',{'rid':rid}).mappings().one()
    evidence=execute('SELECT work_log_id FROM recommendation_work_log_evidence WHERE recommendation_id=:rid',{'rid':rid}).scalars().all()
    authorized=collect_authorized_history(user_id)
    history=authorized['history']
    if history['user_id']!=user_id or not authorized['access']['allowed']:
        raise PermissionError('Access denied.')
    tid=detail['task_id']; minutes=detail['suggested_remaining_focus_minutes']
    if not evidence or not matching_candidate(analyze_duration(history),tid,minutes,evidence):
        raise ValueError('Recommendation evidence changed; dismiss and regenerate.')
    return tid,minutes


def validate_adjustments(snapshot, tid, minutes):
    a=snapshot.adjustments
    if any(a[k] for k in ('availability','hypothetical_tasks','missed_blocks')) or a['allocation']:
        raise ValueError('Unexpected scenario adjustments.')
    if len(a['workload'])!=1 or a['workload'][0]['task_id']!=tid or a['workload'][0]['proposed_remaining_focus_minutes']!=minutes:
        raise ValueError('Recommendation workload changed.')
    unit=snapshot.units.get(tid)
    if unit is None or unit['progress_state']!='NOT_STARTED' or unit['remaining_focus_minutes']>=minutes:
        raise ValueError('Task is no longer eligible.')
    if snapshot.active_version is None or snapshot.pending_activity_count:
        raise ValueError('Active calendar and resolved study activity required.')


def validate_percentage(user_id, rid, snap):
    from app.services.recommendation_percentage_service import analyze_percentage
    require_access(user_id)
    row=owned(user_id,rid,locked=True)
    if row is None: raise LookupError('Recommendation not found.')
    if row['recommendation_type']!='PERCENTAGE' or row['recommendation_state'] not in ('PENDING','PREVIEWED'):
        raise ValueError('Recommendation unavailable.')
    detail=execute('SELECT recommended_allocation_percent FROM recommendation_percentage_changes WHERE recommendation_id=:rid',{'rid':rid}).scalar_one()
    authorized=collect_authorized_history(user_id)
    h=authorized['history']
    if h['user_id']!=user_id or not authorized['access']['allowed'] or snap.user_id!=user_id:
        raise PermissionError('Access denied.')
    candidate=analyze_percentage(h,snap)
    if not candidate or candidate['recommended_percent']!=detail:
        raise ValueError('Allocation recommendation changed; regenerate.')
    reviews={x['review_id'] for x in h['completed_periods'] if x['period_id'] in candidate['period_evidence_ids']}
    saved=set(execute('SELECT review_id FROM recommendation_period_evidence WHERE recommendation_id=:rid',{'rid':rid}).scalars().all())
    if not saved or saved!=reviews:
        raise ValueError('Period evidence changed.')
    options=execute('SELECT * FROM recommendation_percentage_options WHERE recommendation_id=:rid',{'rid':rid}).mappings().all()
    if not matching_percentage_options(candidate,options):
        raise ValueError('Allocation comparison changed; regenerate.')
    return detail


def matching_percentage_options(candidate, rows):
    options=candidate['options']
    if len(rows)!=4 or set(options)!={70,80,90,100} or {r['tested_allocation_percent'] for r in rows}!=set(options):
        return False
    for r in rows:
        option=options[r['tested_allocation_percent']]
        if not option['valid']: return False
        m=option['metrics']
        if (r['projected_unplaced_minutes'],r['calculated_normal_minutes'],r['calculated_reserve_minutes'])!=(m['unscheduled_focus_minutes'],m['normal_minutes'],m['reserve_minutes']): return False
    return True


def validate_percentage_adjustments(snap, percent):
    a=snap.adjustments
    if percent not in (70,80,90,100) or percent==snap.period['allocation_percent']:
        raise ValueError('Invalid allocation change.')
    if any(a[k] for k in ('availability','workload','hypothetical_tasks','missed_blocks')) or len(a['allocation'])!=1 or a['allocation'][0]['proposed_allocation_percent']!=percent:
        raise ValueError('Unexpected allocation adjustments.')
    if snap.active_version is None or snap.pending_activity_count:
        raise ValueError('Active calendar and resolved study activity required.')


def create_duration_preview(user_id,rid):
    try:
        lock_student(user_id)
        require_access(user_id)
        row=owned(user_id,rid,locked=True)
        if row is None: raise LookupError('Recommendation not found.')
        kind=row['recommendation_type']
        if kind=='DURATION': tid,minutes=validate_duration(user_id,rid)
        elif kind not in ('PERCENTAGE','EARLIER_START','WORK_TIME','SMALLER_STEPS'): raise ValueError('Unsupported recommendation type.')
        periods=execute("SELECT period_id FROM planning_periods WHERE user_id=:uid AND period_status='ACTIVE' ORDER BY period_id FOR UPDATE",{'uid':user_id}).scalars().all()
        if len(periods)!=1: raise ValueError('Exactly one active planning period required.')
        period=periods[0]; lock_schedule_period(user_id,period)
        now=utc_now()
        sid=execute("INSERT INTO what_if_scenarios (period_id,title,scenario_status,created_at_utc,updated_at_utc) VALUES (:p,:title,'DRAFT',:now,:now)",{'p':period,'title':f'{kind} recommendation {rid}','now':now}).lastrowid
        if kind=='DURATION': execute('INSERT INTO scenario_task_adjustments (scenario_id,task_id,proposed_remaining_focus_minutes) VALUES (:s,:t,:m)',{'s':sid,'t':tid,'m':minutes})
        snap=load_locked_snapshot(user_id,sid)
        guard=None
        split=None
        if kind=='DURATION': validate_adjustments(snap,tid,minutes)
        elif kind=='PERCENTAGE':
            percent=validate_percentage(user_id,rid,snap)
            execute('INSERT INTO scenario_period_adjustments (scenario_id,proposed_allocation_percent) VALUES (:s,:p)',{'s':sid,'p':percent})
            snap=load_locked_snapshot(user_id,sid)
            validate_percentage_adjustments(snap,percent)
        elif kind=='SMALLER_STEPS':
            split=load_split(user_id,rid,snap)
        else:
            guard=build_placement_guard(user_id,rid,snap,kind)
        comparison=(compare_snapshot(snap,simulated_snapshot=split[0]) if split is not None else
                    compare_snapshot(snap,placement_guard=guard) if guard is not None else compare_snapshot(snap))
        if split is not None: validate_split_comparison(comparison,split[1])
        if guard is not None: validate_risk_comparison(comparison)
        summary={'workflow':'WHAT_IF_PROJECTED_V1','input_fingerprint':fingerprint(snap),'comparison':encode(comparison),'recommendation_id':rid}
        if split is not None:
            summary['smaller_steps']={'ids':list(split[1]),'items':list(split[2])}
        payload=json.dumps(summary,ensure_ascii=True,separators=(',',':'))
        if len(payload.encode('utf-8'))>65535: raise ValueError('Preview too large.')
        pid=execute("INSERT INTO schedule_proposals (period_id,scenario_id,source_input_revision,proposal_reason,proposal_status,summary,created_at_utc) VALUES (:p,:s,:rev,'WHAT_IF','READY',:summary,:now)",{'p':period,'s':sid,'rev':snap.input_revision,'summary':payload,'now':now}).lastrowid
        execute("UPDATE what_if_scenarios SET scenario_status='PREVIEWED',updated_at_utc=:now WHERE scenario_id=:s",{'now':now,'s':sid})
        execute("UPDATE recommendations SET recommendation_state='PREVIEWED' WHERE recommendation_id=:rid",{'rid':rid})
        require_access(user_id)
        db.session.commit()
        return pid
    except Exception:
        db.session.rollback(); raise


def stage_duration_approval(user_id, proposal_id):
    snap,summary=lock_application_inputs(user_id,proposal_id)
    rid=summary.get('recommendation_id')
    if type(rid) is not int or rid<=0: raise ValueError('Invalid recommendation binding.')
    require_access(user_id)
    row=owned(user_id,rid,locked=True)
    if row is None: raise LookupError('Recommendation not found.')
    if row['recommendation_state']!='PREVIEWED': raise ValueError('Recommendation changed.')
    guard=None
    split=None
    if row['recommendation_type']=='DURATION':
        tid,minutes=validate_duration(user_id,rid)
        validate_adjustments(snap,tid,minutes)
    elif row['recommendation_type']=='PERCENTAGE':
        validate_percentage_adjustments(snap,validate_percentage(user_id,rid,snap))
    elif row['recommendation_type'] in ('WORK_TIME','EARLIER_START'):
        guard=build_placement_guard(user_id,rid,snap,row['recommendation_type'])
        comparison=compare_snapshot(snap,placement_guard=guard)
        validate_risk_comparison(comparison)
        if encode(comparison['simulated']['sessions']) != summary['comparison']['simulated']['sessions']:
            raise ValueError('Recommended placement changed; regenerate preview.')
    elif row['recommendation_type']=='SMALLER_STEPS':
        split=load_split(user_id,rid,snap)
        if summary.get('smaller_steps')!={'ids':list(split[1]),'items':list(split[2])}:
            raise ValueError('Task breakdown changed; regenerate preview.')
        comparison=compare_snapshot(snap,simulated_snapshot=split[0])
        validate_split_comparison(comparison,split[1])
        if encode(comparison['simulated']['sessions'])!=summary['comparison']['simulated']['sessions']:
            raise ValueError('Task breakdown calendar changed; regenerate preview.')
    else: raise ValueError('Unsupported recommendation type.')
    options={}
    if guard is not None: options['placement_guard']=guard
    if split is not None: options['split_plan']=split
    version=stage_scenario_approval(user_id,proposal_id,confirmed=True,availability_confirmed=False,**options)
    require_access(user_id)
    changed=execute("UPDATE recommendations SET recommendation_state='APPLIED',applied_schedule_proposal_id=:pid WHERE recommendation_id=:rid AND recommendation_state='PREVIEWED'",{'pid':proposal_id,'rid':rid})
    if changed.rowcount!=1: raise ValueError('Recommendation changed.')
    return version
