from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for
from app.extensions import db
from app.routes.planning import planning_access_required
from app.services.recommendation_access_service import check_recommendation_access
from app.services.recommendation_batch_service import list_owned_recommendations, generate_recommendation_batch
from app.services.recommendation_review_service import review_recommendation, dismiss_recommendation
from app.services.schedule_persistence_service import execute

recommendations_bp=Blueprint('recommendations',__name__,url_prefix='/recommendations')

@recommendations_bp.get('/')
@planning_access_required
def index():
    uid=g.current_user.user_id
    decision=check_recommendation_access(uid)
    db.session.rollback()
    rows=()
    scenarios=()
    if decision['allowed']:
        try:
            rows=list_owned_recommendations(uid)
            scenarios=tuple(dict(r) for r in execute("""SELECT s.scenario_id,s.title FROM what_if_scenarios s JOIN planning_periods p ON p.period_id=s.period_id WHERE p.user_id=:uid AND p.period_status='ACTIVE' AND s.scenario_status IN ('DRAFT','PREVIEWED') ORDER BY s.scenario_id DESC""",{'uid':uid}).mappings().all())
        except PermissionError:
            abort(403)
        finally:
            db.session.rollback()
    return render_template('recommendations/index.html',decision=decision,rows=rows,scenarios=scenarios)

@recommendations_bp.post('/generate')
@planning_access_required
def generate():
    uid=g.current_user.user_id
    db.session.rollback()
    try:
        ids=generate_recommendation_batch(uid,int(request.form.get('scenario_id','')))
        flash('Recommendations available for review.' if ids else 'No supported recommendation is ready yet.','success')
    except PermissionError: abort(403)
    except ValueError: flash('Unable to generate recommendations for this scenario.','error')
    return redirect(url_for('recommendations.index'))

@recommendations_bp.get('/<int:recommendation_id>')
@planning_access_required
def detail(recommendation_id):
    try: result=review_recommendation(g.current_user.user_id,recommendation_id)
    except PermissionError: abort(403)
    if result is None: abort(404)
    return render_template('recommendations/detail.html',result=result)

@recommendations_bp.post('/<int:recommendation_id>/preview')
@planning_access_required
def preview_duration(recommendation_id):
    from app.services.recommendation_application_service import create_duration_preview
    uid=g.current_user.user_id
    db.session.rollback()
    try: pid=create_duration_preview(uid,recommendation_id)
    except PermissionError: abort(403)
    except LookupError: abort(404)
    except ValueError as exc:
        flash(str(exc),'error')
        return redirect(url_for('recommendations.detail',recommendation_id=recommendation_id))
    return redirect(url_for('what_if.preview',proposal_id=pid),code=303)

@recommendations_bp.post('/<int:recommendation_id>/dismiss')
@planning_access_required
def dismiss(recommendation_id):
    uid=g.current_user.user_id
    db.session.rollback()
    try: dismiss_recommendation(uid,recommendation_id)
    except PermissionError: abort(403)
    except LookupError: abort(404)
    except ValueError: abort(409)
    flash('Recommendation dismissed.','success')
    return redirect(url_for('recommendations.index'))
