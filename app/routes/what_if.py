from datetime import datetime, timezone, timedelta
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

what_if_bp = Blueprint('what_if', __name__, url_prefix='/what-if')


def form_integer(form, key, label):
    try:
        return int(form.get(key, ''))
    except (TypeError, ValueError):
        raise ValueError(f'{label}: enter a valid whole number or select an option.') from None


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
    period = get_planning_period(uid, scenario['period_id'])
    if period is None: abort(404)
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
            elif action == 'allocation': adj.set_allocation(*args, form_integer(f, 'percent', 'Scheduling percentage'))
            elif action == 'clear_allocation': adj.clear_allocation(*args)
            elif action == 'availability':
                start, end = (read_deadline(f.get(k), zone) for k in ('start','end'))
                adj.add_availability_adjustment(*args, f.get('kind'), start, end)
            elif action == 'remove_availability': adj.remove_availability_adjustment(*args,form_integer(f, 'id', 'Selected item'))
            elif action == 'workload': adj.set_task_workload(*args,form_integer(f, 'task_id', 'Academic task'),form_integer(f, 'minutes', 'Focus duration'))
            elif action == 'clear_workload': adj.clear_task_workload(*args,form_integer(f, 'id', 'Selected item'))
            elif action == 'hypothetical':
                adj.add_hypothetical_task(*args,title=f.get('title'),task_type_id=form_integer(f, 'task_type_id', 'Task type'),importance=form_integer(f, 'importance', 'Importance'),difficulty=form_integer(f, 'difficulty', 'Difficulty'),estimated_focus_minutes=form_integer(f, 'minutes', 'Focus duration'),splitting_allowed=f.get('splitting')=='yes',subject_id=optional_integer(f.get('subject_id')),other_task_type_name=f.get('other_task_type_name'),deadline_at_utc=read_deadline(f.get('deadline'),zone))
            elif action == 'remove_hypothetical': adj.remove_hypothetical_task(*args,form_integer(f, 'id', 'Selected item'))
            elif action == 'missed': adj.add_missed_block(*args,form_integer(f, 'id', 'Selected item'))
            elif action == 'remove_missed': adj.remove_missed_block(*args,form_integer(f, 'id', 'Selected item'))
            else: abort(400)
            flash('Simulation inputs saved. Your real calendar is unchanged.', 'success')
        except ValueError as exc:
            db.session.rollback()
            flash(str(exc),'error')
        section = {'allocation':'allocation','clear_allocation':'allocation','availability':'availability','remove_availability':'availability','workload':'workload','clear_workload':'workload','hypothetical':'task','remove_hypothetical':'task','missed':'missed','remove_missed':'missed'}.get(action)
        return redirect(url_for('what_if.detail',scenario_id=scenario_id, **({'_anchor':'wi-'+section} if section else {})), code=303)
    tasks = execute('''SELECT et.task_id, et.remaining_focus_minutes, et.subtask_title, mt.title FROM executable_tasks et JOIN main_tasks mt ON mt.main_task_id=et.main_task_id WHERE mt.user_id=:uid AND mt.deleted_at_utc IS NULL AND et.progress_state<>'COMPLETED' AND et.remaining_focus_minutes>0 ORDER BY mt.title,et.task_id''',{'uid':uid}).mappings().all()
    blocks = execute('''SELECT ab.*, mt.title AS main_task_title, et.subtask_title FROM approved_schedule_blocks ab JOIN approved_schedule_versions av ON av.version_id=ab.version_id JOIN executable_tasks et ON et.task_id=ab.task_id JOIN main_tasks mt ON mt.main_task_id=et.main_task_id WHERE av.period_id=:period AND av.superseded_at_utc IS NULL AND mt.user_id=:uid AND ab.block_kind='STUDY' AND ab.start_at_utc>:now AND NOT EXISTS (SELECT 1 FROM work_sessions ws WHERE ws.approved_block_id=ab.approved_block_id) ORDER BY ab.start_at_utc''',{'period':scenario['period_id'],'uid':uid,'now':utc_now()}).mappings().all()
    previews=execute("SELECT proposal_id,proposal_status FROM schedule_proposals WHERE scenario_id=:id AND period_id=:period AND proposal_reason='WHAT_IF' ORDER BY proposal_id DESC",{'id':scenario_id,'period':scenario['period_id']}).mappings().all()
    locked_ids = {row['approved_block_id'] for row in get_locked_blocks(uid, scenario['period_id'])}
    available_blocks = prepare_calendar_blocks(blocks, uid)
    for block in available_blocks:
        block['is_locked'] = block['approved_block_id'] in locked_ids
    from zoneinfo import ZoneInfo
    zone = ZoneInfo(zone) if isinstance(zone, str) else zone
    local_now = utc_now().replace(tzinfo=timezone.utc).astimezone(zone).replace(second=0,microsecond=0) + timedelta(minutes=1)
    local_min = max(local_now.replace(tzinfo=None), datetime.combine(period.start_date, datetime.min.time()))
    local_max = datetime.combine(period.end_date + timedelta(days=1), datetime.min.time())
    adjustments = adj.get_adjustments(uid, scenario_id)
    for row in adjustments['availability']:
        for key in ('start','end'):
            stamp = row[key+'_at_utc']
            stamp = stamp.replace(tzinfo=timezone.utc) if stamp.tzinfo is None else stamp
            row[key+'_local_label'] = stamp.astimezone(zone).strftime('%d %b %Y, %H:%M')
    return render_template('what_if/detail.html',period=period,local_min=local_min.isoformat(timespec='minutes'),local_max=local_max.isoformat(timespec='minutes'),scenario=scenario, adjustments=adjustments,tasks=tasks,blocks=available_blocks,previews=previews,subjects=get_subjects(uid),task_types=get_task_types(),zone=str(zone))

@what_if_bp.get('/preview/<int:proposal_id>')
@planning_access_required
def preview(proposal_id):
    return render_comparison(proposal_id)


def render_comparison(proposal_id, *, recommendation_mode=False):
    uid = g.current_user.user_id
    try:
        result = get_scenario_preview(uid, proposal_id)
    except ValueError as exc:
        flash(str(exc), 'error')
        abort(409)
    if result is None:
        abort(404)
    is_recommendation = type(result['summary'].get('recommendation_id')) is int and result['summary']['recommendation_id'] > 0
    if recommendation_mode and not is_recommendation:
        abort(403)
    c = result['summary']['comparison']
    can_recommendation_approve = (recommendation_mode and is_recommendation and
        not result['is_stale'] and c['base_version_id'] is not None)
    titles = {str(r['task_id']): r['title'] for side in ('baseline','simulated') for r in c[side]['risks'].values()}
    def calendar(rows):
        return prepare_calendar_blocks([{'block_kind':r['kind'],'task_id':r['task_id'],
            'start_at_utc':datetime.fromisoformat(r['start_at_utc']), 'end_at_utc':datetime.fromisoformat(r['end_at_utc']),
            'main_task_title':r.get('title') or titles.get(str(r['task_id'])),
            'is_locked':r['locked'],'original_capacity_kind':r['projected_capacity_kind']} for r in rows],uid)
    placements = explain_placements(c)
    # Display placements in the student's time zone, using the same labels as the calendar.
    for key in ('added','removed'):
        placements[key] = calendar(placements[key])
    placements['moves'] = [{'before':calendar([m['before']])[0], 'after':calendar([m['after']])[0]} for m in placements['moves']]
    return render_template('what_if/preview.html', result=result,c=c,
        recommendation_mode=recommendation_mode, can_recommendation_approve=can_recommendation_approve,
        baseline=calendar(c['baseline']['sessions']), simulated=calendar(c['simulated']['sessions']),
        approved=calendar(c['approved_future_blocks']), placements=placements)


@what_if_bp.post('/preview/<int:proposal_id>/apply')
@planning_access_required
def apply(proposal_id):
    # Retired endpoint: never dispatch to a calendar mutation service, even with valid CSRF.
    abort(403)
