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
    return redirect(url_for('recommendations.review_preview',proposal_id=pid),code=303)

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


@recommendations_bp.get('/preview/<int:proposal_id>')
@planning_access_required
def review_preview(proposal_id):
    from app.routes.what_if import render_comparison
    if not check_recommendation_access(g.current_user.user_id)['allowed']:
        abort(403)
    db.session.rollback()
    return render_comparison(proposal_id, recommendation_mode=True)


@recommendations_bp.post('/preview/<int:proposal_id>/approve')
@planning_access_required
def approve_preview(proposal_id):
    # This is exclusively a premium recommendation workflow, not a simulator action.
    from app.services.what_if_persistence_service import get_scenario_preview
    from app.services.recommendation_application_service import stage_duration_approval
    uid = g.current_user.user_id
    try:
        if not check_recommendation_access(uid)['allowed']:
            abort(403)
        db.session.rollback()
        result = get_scenario_preview(uid, proposal_id)
        if result is None:
            abort(404)
        rid = result['summary'].get('recommendation_id')
        if type(rid) is not int or rid <= 0:
            abort(403)
        if result['proposal_status'] == 'APPROVED' and result['scenario_status'] == 'APPLIED':
            return redirect(url_for('recommendations.review_preview',proposal_id=proposal_id),code=303)
        if result['is_stale']:
            raise ValueError('This recommendation preview is outdated. Generate a fresh preview.')
        if request.form.get('confirmed') != 'yes':
            raise ValueError('Explicit recommendation approval is required.')
        db.session.rollback()
        stage_duration_approval(uid, proposal_id)
        db.session.commit()
    except (PermissionError, LookupError):
        db.session.rollback()
        abort(403)
    except ValueError as exc:
        db.session.rollback()
        flash(str(exc),'error')
    except Exception:
        db.session.rollback()
        raise
    else:
        flash('Recommendation approved. Your academic calendar has been updated.','success')
    return redirect(url_for('recommendations.review_preview',proposal_id=proposal_id),code=303)
