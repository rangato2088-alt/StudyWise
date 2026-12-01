from datetime import datetime, timezone
from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for
from app.extensions import db
from app.routes.planning import planning_access_required
from app.routes.schedules import prepare_calendar_blocks
from app.routes.tasks import read_deadline, optional_integer
from app.services.planning_period_service import get_planning_period
from app.services.availability_occurrence_service import get_student_timezone
from app.services.subject_service import get_subjects
from app.services.task_service import get_task_types
from app.services.schedule_persistence_service import execute, utc_now
from app.services.what_if_scenario_service import create_scenario, get_scenario, get_scenarios, rename_scenario, discard_scenario
from app.services import what_if_adjustment_service as adj
from app.services.what_if_persistence_service import save_scenario_preview, get_scenario_preview
from app.services.what_if_ui_service import explain_placements
from app.services.schedule_lock_service import get_locked_blocks
from app.services.what_if_atomic_approval_service import stage_scenario_approval
from app.services.confirmed_postponement_service import single_postponement, stage_confirmed_postponement

what_if_bp = Blueprint('what_if', __name__, url_prefix='/what-if')

@what_if_bp.get("/")
@planning_access_required
def workspace_entry():
    from app.routes.planning import open_period_tool
    return open_period_tool("simulator")


@what_if_bp.route('/period/<int:period_id>', methods=['GET','POST'])
@planning_access_required
def index(period_id):
    uid = g.current_user.user_id
    period = get_planning_period(uid, period_id)
    if period is None: abort(404)
    if request.method == 'POST':
        db.session.rollback()
        try:
            sid = create_scenario(uid, period_id, request.form.get('title'))
            return redirect(url_for('what_if.detail', scenario_id=sid))
        except ValueError as exc:
            flash(str(exc), 'error')
            return redirect(url_for('what_if.index', period_id=period_id))
    return render_template('what_if/index.html', period=period, scenarios=get_scenarios(uid,period_id))

@what_if_bp.route('/scenario/<int:scenario_id>', methods=['GET','POST'])
@planning_access_required
def detail(scenario_id):
    uid = g.current_user.user_id
    scenario = get_scenario(uid, scenario_id)
    if scenario is None: abort(404)
    zone = get_student_timezone(uid)
    if request.method == 'POST':
        f = request.form
        action = f.get('action')
        db.session.rollback()
        try:
            args = (uid, scenario_id)
            if action == 'rename': rename_scenario(*args, f.get('title'))
            elif action == 'discard': discard_scenario(*args)
            elif action == 'generate':
                pid = save_scenario_preview(*args)
                return redirect(url_for('what_if.preview', proposal_id=pid))
            elif action == 'allocation': adj.set_allocation(*args, int(f.get('percent','')))
            elif action == 'clear_allocation': adj.clear_allocation(*args)
            elif action == 'availability':
                start, end = (read_deadline(f.get(k), zone) for k in ('start','end'))
                adj.add_availability_adjustment(*args, f.get('kind'), start, end)
            elif action == 'remove_availability': adj.remove_availability_adjustment(*args,int(f.get('id','')))
            elif action == 'workload': adj.set_task_workload(*args,int(f.get('task_id','')),int(f.get('minutes','')))
            elif action == 'clear_workload': adj.clear_task_workload(*args,int(f.get('id','')))
            elif action == 'hypothetical':
                adj.add_hypothetical_task(*args,title=f.get('title'),task_type_id=int(f.get('task_type_id','')),importance=int(f.get('importance','')),difficulty=int(f.get('difficulty','')),estimated_focus_minutes=int(f.get('minutes','')),splitting_allowed=f.get('splitting')=='yes',subject_id=optional_integer(f.get('subject_id')),other_task_type_name=f.get('other_task_type_name'),deadline_at_utc=read_deadline(f.get('deadline'),zone))
            elif action == 'remove_hypothetical': adj.remove_hypothetical_task(*args,int(f.get('id','')))
            elif action == 'missed': adj.add_missed_block(*args,int(f.get('id','')))
            elif action == 'remove_missed': adj.remove_missed_block(*args,int(f.get('id','')))
            else: abort(400)
            flash('Scenario updated.', 'success')
        except ValueError as exc:
            db.session.rollback()
            flash(str(exc),'error')
        return redirect(url_for('what_if.detail',scenario_id=scenario_id))
    tasks = execute('''SELECT et.task_id, et.remaining_focus_minutes, et.subtask_title, mt.title FROM executable_tasks et JOIN main_tasks mt ON mt.main_task_id=et.main_task_id WHERE mt.user_id=:uid AND mt.deleted_at_utc IS NULL AND et.progress_state<>'COMPLETED' AND et.remaining_focus_minutes>0 ORDER BY mt.title,et.task_id''',{'uid':uid}).mappings().all()
    blocks = execute('''SELECT ab.*, mt.title AS main_task_title, et.subtask_title FROM approved_schedule_blocks ab JOIN approved_schedule_versions av ON av.version_id=ab.version_id JOIN executable_tasks et ON et.task_id=ab.task_id JOIN main_tasks mt ON mt.main_task_id=et.main_task_id WHERE av.period_id=:period AND av.superseded_at_utc IS NULL AND mt.user_id=:uid AND ab.block_kind='STUDY' AND ab.start_at_utc>:now AND NOT EXISTS (SELECT 1 FROM work_sessions ws WHERE ws.approved_block_id=ab.approved_block_id) ORDER BY ab.start_at_utc''',{'period':scenario['period_id'],'uid':uid,'now':utc_now()}).mappings().all()
    previews=execute("SELECT proposal_id,proposal_status FROM schedule_proposals WHERE scenario_id=:id AND period_id=:period AND proposal_reason='WHAT_IF' ORDER BY proposal_id DESC",{'id':scenario_id,'period':scenario['period_id']}).mappings().all()
    locked_ids = {row['approved_block_id'] for row in get_locked_blocks(uid, scenario['period_id'])}
    available_blocks = prepare_calendar_blocks(blocks, uid)
    for block in available_blocks:
        block['is_locked'] = block['approved_block_id'] in locked_ids
    return render_template('what_if/detail.html',scenario=scenario, adjustments=adj.get_adjustments(uid,scenario_id),tasks=tasks,blocks=available_blocks,previews=previews,subjects=get_subjects(uid),task_types=get_task_types(),zone=str(zone))

@what_if_bp.get('/preview/<int:proposal_id>')
@planning_access_required
def preview(proposal_id):
    uid=g.current_user.user_id
    try:
        result=get_scenario_preview(uid,proposal_id)
    except ValueError as exc:
        flash(str(exc),'error')
        abort(409)
    if result is None: abort(404)
    c=result['summary']['comparison']
    adjustments = adj.get_adjustments(uid, result['scenario_id']) if not result['is_stale'] else None
    needs_availability = bool(adjustments and (adjustments['availability'] or adjustments['missed_blocks']))
    can_apply = not result['is_stale'] and c['base_version_id'] is not None
    titles={str(r['task_id']):r['title'] for r in c['baseline']['risks'].values()}
    def calendar(rows):
        return prepare_calendar_blocks([{'block_kind':r['kind'],'task_id':r['task_id'],'start_at_utc':datetime.fromisoformat(r['start_at_utc']),'end_at_utc':datetime.fromisoformat(r['end_at_utc']),'main_task_title':r.get('title',titles.get(str(r['task_id']))),'is_locked':r['locked'],'original_capacity_kind':r['projected_capacity_kind']} for r in rows],uid)
    return render_template('what_if/preview.html',result=result,c=c,can_apply=can_apply,needs_availability=needs_availability,can_postpone=can_apply and single_postponement(adjustments),baseline=calendar(c['baseline']['sessions']),simulated=calendar(c['simulated']['sessions']),approved=calendar(c['approved_future_blocks']),placements=explain_placements(c))


@what_if_bp.post('/preview/<int:proposal_id>/apply')
@planning_access_required
def apply(proposal_id):
    uid = g.current_user.user_id
    try:
        result = get_scenario_preview(uid, proposal_id)
        if result is None:
            abort(404)
        if result['proposal_status'] == 'APPROVED' and result['scenario_status'] == 'APPLIED':
            flash('This scenario has already been applied.', 'success')
            return redirect(url_for('what_if.preview', proposal_id=proposal_id), code=303)
        if result['is_stale']:
            raise ValueError('Outdated simulation. Regenerate before applying.')
        if request.form.get('confirmed') != 'yes':
            raise ValueError('Explicit scenario approval is required.')
        # Start a fresh transaction after the read-only preview check.
        db.session.rollback()
        availability_confirmed = request.form.get('availability_confirmed') == 'yes'
        if result['summary'].get('recommendation_id') is not None:
            from app.services.recommendation_application_service import stage_duration_approval
            stage_duration_approval(uid,proposal_id)
        elif request.form.get('postponement_confirmed') == 'yes':
            stage_confirmed_postponement(uid, proposal_id, confirmed=True,
                availability_confirmed=availability_confirmed, postponement_confirmed=True)
        else:
            stage_scenario_approval(uid, proposal_id, confirmed=True,
                availability_confirmed=availability_confirmed)
        db.session.commit()
    except (PermissionError, LookupError):
        db.session.rollback()
        abort(403)
    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), 'error')
    except Exception:
        db.session.rollback()
        raise
    else:
        flash('Scenario applied successfully. Your academic calendar has been updated.', 'success')
    return redirect(url_for('what_if.preview', proposal_id=proposal_id), code=303)
