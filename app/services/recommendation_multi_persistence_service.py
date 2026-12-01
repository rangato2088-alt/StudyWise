"""Internal advisory persistence; caller owns commit and rollback."""
from datetime import timezone
from zoneinfo import ZoneInfo
from app.services.schedule_persistence_service import execute
from app.services.planning_period_service import lock_student
from app.services.recommendation_access_service import collect_authorized_history
from app.services.recommendation_readiness_service import evaluate_history_readiness
from app.services.what_if_snapshot_service import load_locked_snapshot
from app.services.recommendation_work_time_service import analyze_work_time
from app.services.recommendation_percentage_service import analyze_percentage
from app.services.recommendation_earlier_start_service import analyze_earlier_start


def stage_multi_recommendations(user_id, scenario_id):
    """Use an existing owned editable scenario only as a source of live inputs.
    Never apply its adjustments, accept client evidence, or commit independently.
    """
    if type(user_id) is not int or user_id <= 0:
        raise ValueError('Invalid student identifier.')
    lock_student(user_id)
    authorized = collect_authorized_history(user_id)
    h, a = authorized['history'], authorized['access']
    if h['user_id'] != user_id or not a['allowed']:
        raise PermissionError('Invalid recommendation access.')
    r = evaluate_history_readiness(h)
    if not r['global_ready']:
        return ()
    snap = load_locked_snapshot(user_id, scenario_id)
    if snap.user_id != user_id:
        raise ValueError('Snapshot owner mismatch.')
    now = h['as_of_utc']
    availability = tuple((x['start_at_utc'],x['end_at_utc']) for x in snap.availability if x['end_at_utc'] > now)
    starts = {}
    for b in snap.approved_blocks:
        if b['block_kind']=='STUDY' and b['start_at_utc'] > now:
            tid=b['task_id']; starts[tid]=min(starts.get(tid,b['start_at_utc']),b['start_at_utc'])
    logs={x['work_log_id'] for x in h['sessions']}
    tasks={x['task_id'] for x in h['tasks']}
    candidates=[]
    def add(kind,c,details,review_ids=()):
        evidence=tuple(c.get('work_log_ids',()))
        if len(set(evidence))!=len(evidence) or not set(evidence)<=logs or not (evidence or review_ids):
            raise ValueError('Invalid recommendation evidence.')
        candidates.append((kind,c,details,evidence,review_ids))
    if r['types']['WORK_TIME']['type_ready']:
        c=analyze_work_time(h,availability)
        if c:
            start,end=c['start_at_utc'],c['end_at_utc']
            if not now <= start < end or not any(x<=start and end<=y for x,y in availability):
                raise ValueError('Invalid recommended window.')
            zone=ZoneInfo(h['timezone_name'])
            local_start=start.replace(tzinfo=timezone.utc).astimezone(zone)
            local_end=end.replace(tzinfo=timezone.utc).astimezone(zone)
            # Weekly local-time schema cannot represent midnight or offset changes safely.
            if local_start.date()==local_end.date() and local_start.utcoffset()==local_end.utcoffset() and local_start.time()<local_end.time():
                add('WORK_TIME',c,[("INSERT INTO recommendation_work_time_windows (recommendation_id,candidate_number,iso_weekday,start_local_time,end_local_time,supporting_session_count) VALUES (:id,1,:day,:start,:end,:count)",dict(day=local_start.isoweekday(),start=local_start.time(),end=local_end.time(),count=c['preferred_count']))])
    if r['types']['EARLIER_START']['type_ready']:
        for c in analyze_earlier_start(h,starts,availability):
            tid=c['task_id']; start=c['proposed_start_at_utc']
            if tid not in tasks or tid not in starts or not now<start<starts[tid] or not any(x<=start<y for x,y in availability):
                raise ValueError('Invalid earlier start evidence.')
            add('EARLIER_START',c,[("INSERT INTO recommendation_earlier_start_changes (recommendation_id,task_id,proposed_start_at_utc) VALUES (:id,:task,:start)",dict(task=tid,start=start))])
    if r['types']['PERCENTAGE']['type_ready']:
        c=analyze_percentage(h,snap)
        if c and c['recommended_percent'] is not None:
            options=c['options']; p=c['recommended_percent']
            if p not in (70,80,90,100) or c['period_id']!=snap.period_id or c['input_revision']!=snap.input_revision:
                raise ValueError('Invalid allocation recommendation.')
            # Existing schema has no representation for infeasible options.
            if set(options)=={70,80,90,100} and all(o['valid'] for o in options.values()):
                periods=set(c['period_evidence_ids']); owned={x['period_id'] for x in h['completed_periods']}
                if not periods or not periods<=owned:
                    raise ValueError('Invalid period evidence.')
                reviews=tuple(sorted({x['review_id'] for x in h['completed_periods'] if x['period_id'] in periods}))
                details=[("INSERT INTO recommendation_percentage_changes (recommendation_id,recommended_allocation_percent) VALUES (:id,:percent)",dict(percent=p))]
                for percent,o in sorted(options.items()):
                    m=o['metrics']; values=[m[k] for k in ('unscheduled_focus_minutes','normal_minutes','reserve_minutes')]
                    if any(type(v) is not int or not 0<=v<=4294967295 for v in values):
                        raise ValueError('Invalid allocation metrics.')
                    details.append(("INSERT INTO recommendation_percentage_options (recommendation_id,tested_allocation_percent,projected_unplaced_minutes,calculated_normal_minutes,calculated_reserve_minutes) VALUES (:id,:percent,:unplaced,:normal,:reserve)",dict(percent=percent,unplaced=values[0],normal=values[1],reserve=values[2])))
                add('PERCENTAGE',dict(c,limitation='Projected capacity only; historical reviews establish eligibility. Recalculate before application.'),details,reviews)
    if not candidates:
        return ()
    rid=execute("""INSERT INTO recommendation_readiness_evaluations (user_id,evaluated_at_utc,history_start_date,history_end_date,elapsed_eligible_days,distinct_active_dates,verified_work_session_count,global_ready) VALUES (:user_id,:evaluated_at_utc,:history_start_date,:history_end_date,:elapsed_eligible_days,:distinct_active_dates,:verified_work_session_count,:global_ready)""",r).lastrowid
    for kind,gate in r['types'].items():
        execute("INSERT INTO recommendation_type_readiness (readiness_evaluation_id,recommendation_type,relevant_example_count,type_ready,reason) VALUES (:rid,:kind,:relevant_example_count,:type_ready,:reason)",dict(gate,rid=rid,kind=kind))
    execute("INSERT INTO recommendation_access_checks (readiness_evaluation_id,consent_id,entitlement_id,access_allowed,decision_code,checked_at_utc) VALUES (:rid,:consent,:entitlement,1,'ALLOWED',:now)",dict(rid=rid,consent=a['consent_id'],entitlement=a['entitlement_id'],now=now))
    ids=[]
    for kind,c,details,evidence,reviews in candidates:
        ident=execute("INSERT INTO recommendations (readiness_evaluation_id,recommendation_type,generated_at_utc,evidence_start_date,evidence_end_date,evidence_record_count,reason,limitation) VALUES (:rid,:kind,:now,:start,:end,:count,:reason,:limitation)",dict(rid=rid,kind=kind,now=now,start=h['history_start_date'],end=h['history_end_date'],count=len(evidence)+len(reviews),reason=c['reason'],limitation=c['limitation'])).lastrowid
        for sql,params in details:
            execute(sql,dict(params,id=ident))
        for log in evidence:
            execute("INSERT INTO recommendation_work_log_evidence (recommendation_id,work_log_id) VALUES (:id,:log)",dict(id=ident,log=log))
        for review in reviews:
            execute("INSERT INTO recommendation_period_evidence (recommendation_id,review_id) VALUES (:id,:review)",dict(id=ident,review=review))
        ids.append(ident)
    return tuple(ids)
