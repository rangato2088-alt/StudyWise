"""Internal recommendation batch and retrieval API; authenticated owner only."""
from app.extensions import db
from app.services.planning_period_service import lock_student
from app.services.schedule_persistence_service import execute
from app.services.recommendation_access_service import check_recommendation_access
from app.services.recommendation_persistence_service import stage_duration_recommendations
from app.services.recommendation_multi_persistence_service import stage_multi_recommendations
from app.services.recommendation_smaller_persistence_service import stage_smaller_step_recommendations


def require_access(user_id):
    if type(user_id) is not int or user_id <= 0:
        raise ValueError('Invalid student identifier.')
    decision = check_recommendation_access(user_id)
    if not decision['allowed']:
        raise PermissionError(decision['decision_code'])
    return decision


def pending_ids(user_id):
    return tuple(row['recommendation_id'] for row in execute('''
        SELECT r.recommendation_id FROM recommendations r
        JOIN recommendation_readiness_evaluations e
          ON e.readiness_evaluation_id=r.readiness_evaluation_id
        WHERE e.user_id=:uid AND r.recommendation_state IN ('PENDING','PREVIEWED')
        ORDER BY r.recommendation_id FOR UPDATE''', {'uid':user_id}).mappings().all())


def generate_recommendation_batch(user_id, scenario_id):
    """Standalone transaction boundary, never call with pending unrelated writes.
    Scenario is a student-owned editable snapshot reference, not client evidence.
    An outstanding batch is returned rather than duplicated.
    Smaller steps require proof of an explicitly approved later replacement.
    """
    try:
        if type(user_id) is not int or user_id <= 0 or type(scenario_id) is not int or scenario_id <= 0:
            raise ValueError('Invalid identifier.')
        lock_student(user_id)
        require_access(user_id)
        from app.services.what_if_snapshot_service import load_locked_snapshot
        snapshot = load_locked_snapshot(user_id, scenario_id)
        if snapshot.user_id != user_id:
            raise ValueError('Snapshot owner mismatch.')
        existing = pending_ids(user_id)
        if existing:
            db.session.rollback()
            return existing
        result = tuple(stage_duration_recommendations(user_id)) + tuple(stage_multi_recommendations(user_id, scenario_id)) + tuple(stage_smaller_step_recommendations(user_id))
        require_access(user_id)
        db.session.commit()
        return result
    except Exception:
        db.session.rollback()
        raise


def list_owned_recommendations(user_id):
    """Standalone read; recheck access, return owned metadata only."""
    try:
        require_access(user_id)
        rows = execute('''SELECT r.recommendation_id,r.recommendation_type,
          r.generated_at_utc,r.evidence_start_date,r.evidence_end_date,
          r.evidence_record_count,r.reason,r.limitation,r.recommendation_state
          FROM recommendations r JOIN recommendation_readiness_evaluations e
            ON e.readiness_evaluation_id=r.readiness_evaluation_id
          WHERE e.user_id=:uid ORDER BY r.generated_at_utc DESC,r.recommendation_id DESC''',
          {'uid':user_id}).mappings().all()
        return tuple(dict(row) for row in rows)
    finally:
        db.session.rollback()
