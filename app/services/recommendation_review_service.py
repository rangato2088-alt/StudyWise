"""Owner-scoped recommendation review; no academic mutation."""
from app.extensions import db
from app.services.planning_period_service import lock_student
from app.services.schedule_persistence_service import execute
from app.services.recommendation_batch_service import require_access

DETAILS = {
    'DURATION': ('SELECT task_id,suggested_remaining_focus_minutes,estimation_method FROM recommendation_duration_changes WHERE recommendation_id=:rid',),
    'PERCENTAGE': ('SELECT recommended_allocation_percent FROM recommendation_percentage_changes WHERE recommendation_id=:rid', 'SELECT * FROM recommendation_percentage_options WHERE recommendation_id=:rid ORDER BY tested_allocation_percent'),
    'WORK_TIME': ('SELECT iso_weekday,start_local_time,end_local_time,supporting_session_count FROM recommendation_work_time_windows WHERE recommendation_id=:rid ORDER BY candidate_number',),
    'EARLIER_START': ('SELECT task_id,proposed_start_at_utc FROM recommendation_earlier_start_changes WHERE recommendation_id=:rid',),
    'SMALLER_STEPS': ('SELECT target_task_id FROM recommendation_smaller_step_changes WHERE recommendation_id=:rid','SELECT step_order,suggested_step_title,suggested_focus_minutes FROM recommendation_smaller_step_items WHERE recommendation_id=:rid ORDER BY step_order'),
}

def owned(user_id, recommendation_id, locked=False):
    if type(recommendation_id) is not int or recommendation_id <= 0:
        raise ValueError('Invalid recommendation identifier.')
    sql = """SELECT r.* FROM recommendations r
        JOIN recommendation_readiness_evaluations e ON e.readiness_evaluation_id=r.readiness_evaluation_id
        WHERE e.user_id=:uid AND r.recommendation_id=:rid"""
    return execute(sql + (' FOR UPDATE' if locked else ''), {'uid':user_id,'rid':recommendation_id}).mappings().one_or_none()

def review_recommendation(user_id, recommendation_id):
    try:
        require_access(user_id)
        row=owned(user_id,recommendation_id)
        if row is None: return None
        queries=DETAILS.get(row['recommendation_type'])
        if queries is None: raise ValueError('Unknown recommendation type.')
        return {'recommendation':dict(row),'details':tuple(tuple(dict(x) for x in execute(sql,{'rid':recommendation_id}).mappings().all()) for sql in queries)}
    finally:
        db.session.rollback()

def dismiss_recommendation(user_id,recommendation_id):
    try:
        lock_student(user_id)
        require_access(user_id)
        row=owned(user_id,recommendation_id,locked=True)
        if row is None: raise LookupError('Recommendation not found.')
        if row['recommendation_state']=='DISMISSED':
            db.session.rollback()
            return False
        if row['recommendation_state'] not in ('PENDING','PREVIEWED'):
            raise ValueError('Only outstanding recommendations can be dismissed.')
        result=execute("UPDATE recommendations SET recommendation_state='DISMISSED' WHERE recommendation_id=:rid AND recommendation_state IN ('PENDING','PREVIEWED')",{'rid':recommendation_id})
        if result.rowcount != 1: raise ValueError('Recommendation changed.')
        require_access(user_id)
        db.session.commit()
        return True
    except Exception:
        db.session.rollback()
        raise
