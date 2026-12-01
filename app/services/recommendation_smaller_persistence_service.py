"""Persist smaller-step advice from authenticated, proven postponements only."""
from collections import defaultdict
from datetime import timezone
from zoneinfo import ZoneInfo
from app.services.planning_period_service import lock_student
from app.services.schedule_persistence_service import execute
from app.services.recommendation_access_service import collect_authorized_history
from app.services.recommendation_readiness_service import evaluate_history_readiness
from app.services.recommendation_smaller_steps_service import analyze_smaller_steps
from app.services.confirmed_postponement_service import collect_verified_postponements


def evaluate_smaller_evidence(history):
    readiness = evaluate_history_readiness(history)
    if not readiness['global_ready']:
        return readiness, (), ()
    # MySQL BOOLEAN is TINYINT(1); normalize trusted database values.
    history = dict(history,tasks=tuple(dict(t,splitting_allowed=(t.get('splitting_allowed') in (1,True))) for t in history['tasks']))
    events = collect_verified_postponements(history['user_id'],history['as_of_utc'])
    tasks = {t['task_id']:t for t in history['tasks']}
    events = tuple(e for e in events if e['task_id'] in tasks)
    candidates = analyze_smaller_steps(history,events)
    seen = defaultdict(set)
    started = {s['task_id'] for s in history['sessions']}
    now=history['as_of_utc']
    for event in events:
        task=tasks[event['task_id']]
        at=event['postponed_at_utc']
        if (event['user_id']==history['user_id'] and event['event_kind']=='EXPLICIT_POSTPONEMENT'
            and task['progress_state']=='NOT_STARTED' and task.get('completed_at_utc') is None
            and task['task_id'] not in started and task['unit_kind']=='STANDALONE' and task['splitting_allowed']
            and task['remaining_focus_minutes']>=60 and task.get('created_at_utc') is not None
            and task['created_at_utc']<=at<=now and (task.get('deadline_at_utc') is None or task['deadline_at_utc']>now)):
            seen[task['task_id']].add(at)
    gate = dict(relevant_example_count=max(map(len,seen.values()),default=0),type_ready=bool(candidates),
        reason='Verified explicit postponement evidence available.' if candidates else 'Need three distinct confirmed postponements of an eligible unfinished task.')
    readiness['types']['SMALLER_STEPS']=gate
    return readiness,candidates,events


def stage_smaller_step_recommendations(user_id):
    """Generate and save advisory recommendations; caller controls commit/rollback."""
    if type(user_id) is not int or user_id<=0:
        raise ValueError('Invalid student identifier.')
    lock_student(user_id)
    authorized=collect_authorized_history(user_id)
    history,access=authorized['history'],authorized['access']
    if history['user_id']!=user_id or not access['allowed']:
        raise PermissionError('Invalid recommendation access.')
    readiness,candidates,events=evaluate_smaller_evidence(history)
    if not readiness['global_ready'] or not readiness['types']['SMALLER_STEPS']['type_ready'] or not candidates:
        return ()
    tasks={t['task_id']:t for t in history['tasks']}
    proof={e['event_id']:e for e in events}
    zone=ZoneInfo(history['timezone_name'])
    prepared=[]
    for c in candidates:
        tid=c['target_task_id']; ids=tuple(c['postponement_event_ids']); items=tuple(c['items'])
        if c['recommendation_type']!='SMALLER_STEPS' or tid not in tasks or len(ids)<3 or len(ids)!=len(set(ids)):
            raise ValueError('Invalid smaller-step evidence.')
        if any(i not in proof or proof[i]['user_id']!=user_id or proof[i]['task_id']!=tid or proof[i]['event_kind']!='EXPLICIT_POSTPONEMENT' for i in ids):
            raise ValueError('Foreign postponement evidence.')
        if not items or [i['step_order'] for i in items]!=list(range(1,len(items)+1)) or any(type(i['suggested_focus_minutes']) is not int or i['suggested_focus_minutes']<=0 or not isinstance(i['suggested_step_title'],str) or not 1<=len(i['suggested_step_title'])<=240 for i in items):
            raise ValueError('Invalid proposed task steps.')
        if sum(i['suggested_focus_minutes'] for i in items)!=tasks[tid]['remaining_focus_minutes']:
            raise ValueError('Task breakdown changes the workload.')
        dates=[proof[i]['postponed_at_utc'].replace(tzinfo=timezone.utc).astimezone(zone).date() for i in ids]
        prepared.append((c,ids,items,min(dates),max(dates)))
    # Use identical relational readiness/access tables to the other recommendation types.
    rid=execute('''INSERT INTO recommendation_readiness_evaluations
      (user_id,evaluated_at_utc,history_start_date,history_end_date,elapsed_eligible_days,distinct_active_dates,verified_work_session_count,global_ready)
      VALUES (:user_id,:evaluated_at_utc,:history_start_date,:history_end_date,:elapsed_eligible_days,:distinct_active_dates,:verified_work_session_count,:global_ready)''',readiness).lastrowid
    for kind,gate in readiness['types'].items():
        execute('''INSERT INTO recommendation_type_readiness
          (readiness_evaluation_id,recommendation_type,relevant_example_count,type_ready,reason)
          VALUES (:rid,:kind,:relevant_example_count,:type_ready,:reason)''',dict(gate,rid=rid,kind=kind))
    execute('''INSERT INTO recommendation_access_checks
      (readiness_evaluation_id,consent_id,entitlement_id,access_allowed,decision_code,checked_at_utc)
      VALUES (:rid,:consent_id,:entitlement_id,1,'ALLOWED',:now)''',dict(rid=rid,consent_id=access['consent_id'],entitlement_id=access['entitlement_id'],now=history['as_of_utc']))
    result=[]
    for c,ids,items,first,last in prepared:
        ident=execute('''INSERT INTO recommendations
          (readiness_evaluation_id,recommendation_type,generated_at_utc,evidence_start_date,evidence_end_date,evidence_record_count,reason,limitation)
          VALUES (:rid,'SMALLER_STEPS',:now,:first,:last,:count,:reason,:limitation)''',dict(c,rid=rid,now=history['as_of_utc'],first=first,last=last,count=len(ids))).lastrowid
        execute('INSERT INTO recommendation_smaller_step_changes (recommendation_id,target_task_id) VALUES (:id,:task)',dict(id=ident,task=c['target_task_id']))
        for item in items:
            execute('''INSERT INTO recommendation_smaller_step_items
              (recommendation_id,step_order,suggested_step_title,suggested_focus_minutes)
              VALUES (:id,:step_order,:suggested_step_title,:suggested_focus_minutes)''',dict(item,id=ident))
        for event in ids:
            execute('INSERT INTO recommendation_postponement_evidence (recommendation_id,postponement_event_id) VALUES (:id,:event)',dict(id=ident,event=event))
        result.append(ident)
    return tuple(result)
