"""Internal persistence for duration recommendations. Caller owns transaction.
Never accept candidate data from an HTTP request.
"""
from app.services.schedule_persistence_service import execute
from app.services.planning_period_service import lock_student
from app.services.recommendation_access_service import collect_authorized_history
from app.services.recommendation_readiness_service import evaluate_history_readiness
from app.services.recommendation_duration_service import analyze_duration


def stage_duration_recommendations(user_id):
    """Generate from owned evidence under student lock; no commit or rollback."""
    if type(user_id) is not int or user_id <= 0:
        raise ValueError('Invalid student identifier.')
    lock_student(user_id)
    authorized = collect_authorized_history(user_id)
    history = authorized['history']
    access = authorized['access']
    if history['user_id'] != user_id or not access['allowed']:
        raise PermissionError('Invalid recommendation access.')
    readiness = evaluate_history_readiness(history)
    if not readiness['global_ready'] or not readiness['types']['DURATION']['type_ready']:
        return ()
    candidates = analyze_duration(history)
    if not candidates:
        return ()
    logs = {r['work_log_id'] for r in history['sessions']}
    tasks = {r['task_id'] for r in history['tasks']}
    # Validate all candidates before staging any writes.
    for c in candidates:
        if (c['recommendation_type'] != 'DURATION' or c['task_id'] not in tasks
                or not c['work_log_ids'] or not set(c['work_log_ids']) <= logs
                or len(set(c['work_log_ids'])) != len(c['work_log_ids'])):
            raise ValueError('Invalid duration evidence.')
        if not 0 < c['proposed_remaining_focus_minutes'] <= 4294967295:
            raise ValueError('Invalid duration estimate.')
    rid = execute("""INSERT INTO recommendation_readiness_evaluations
        (user_id,evaluated_at_utc,history_start_date,history_end_date,
         elapsed_eligible_days,distinct_active_dates,verified_work_session_count,global_ready)
        VALUES (:user_id,:evaluated_at_utc,:history_start_date,:history_end_date,
         :elapsed_eligible_days,:distinct_active_dates,:verified_work_session_count,:global_ready)""", readiness).lastrowid
    for kind, gate in readiness['types'].items():
        execute("""INSERT INTO recommendation_type_readiness
          (readiness_evaluation_id,recommendation_type,relevant_example_count,type_ready,reason)
          VALUES (:rid,:kind,:relevant_example_count,:type_ready,:reason)""", dict(gate,rid=rid,kind=kind))
    execute("""INSERT INTO recommendation_access_checks
      (readiness_evaluation_id,consent_id,entitlement_id,access_allowed,decision_code,checked_at_utc)
      VALUES (:rid,:consent_id,:entitlement_id,1,'ALLOWED',:now)""",
      dict(rid=rid,consent_id=access['consent_id'],entitlement_id=access['entitlement_id'],now=history['as_of_utc']))
    ids=[]
    for c in candidates:
        ident=execute("""INSERT INTO recommendations
          (readiness_evaluation_id,recommendation_type,generated_at_utc,evidence_start_date,evidence_end_date,evidence_record_count,reason,limitation)
          VALUES (:rid,'DURATION',:now,:history_start_date,:history_end_date,:count,:reason,:limitation)""",
          dict(c,rid=rid,now=history['as_of_utc'],count=len(c['work_log_ids']))).lastrowid
        execute("""INSERT INTO recommendation_duration_changes
          (recommendation_id,task_id,suggested_remaining_focus_minutes,estimation_method)
          VALUES (:id,:task_id,:proposed_remaining_focus_minutes,'MEDIAN_DURATION')""",dict(c,id=ident))
        for log_id in c['work_log_ids']:
            execute("""INSERT INTO recommendation_work_log_evidence
              (recommendation_id,work_log_id) VALUES (:id,:log_id)""",dict(id=ident,log_id=log_id))
        ids.append(ident)
    return tuple(ids)
