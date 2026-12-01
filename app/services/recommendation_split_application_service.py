"""Smaller-step preview and staging. Caller holds student lock and owns transaction."""
from dataclasses import replace
from app.services.what_if_snapshot_service import freeze
from app.services.schedule_persistence_service import execute
from app.services.recommendation_access_service import collect_authorized_history
from app.services.recommendation_smaller_persistence_service import evaluate_smaller_evidence

SYNTHETIC_BASE = 3 * 2**64


def validate_items(items, total):
    items = tuple(dict(x) for x in items)
    if not 2 <= len(items) <= 100 or [x['step_order'] for x in items] != list(range(1,len(items)+1)):
        raise ValueError('Invalid task step order.')
    if any(type(x['suggested_focus_minutes']) is not int or not 1 <= x['suggested_focus_minutes'] <= 60 or not isinstance(x['suggested_step_title'],str) or not 1 <= len(x['suggested_step_title'].strip()) <= 240 for x in items):
        raise ValueError('Invalid task step.')
    if sum(x['suggested_focus_minutes'] for x in items) != total:
        raise ValueError('Task workload changed.')
    return items


def split_snapshot(snap, tid, items):
    if snap.active_version is None or snap.pending_activity_count or any(snap.adjustments.values()):
        raise ValueError('A clean active calendar is required.')
    unit = snap.units.get(tid)
    if unit is None or unit['unit_kind'] != 'STANDALONE' or unit['progress_state'] != 'NOT_STARTED' or unit['completed_at_utc'] is not None or not unit['splitting_allowed']:
        raise ValueError('Task is no longer eligible for conversion.')
    parent_id = unit['main_task_id']
    parent = snap.parents[parent_id]
    if parent['user_id'] != snap.user_id or parent['task_kind'] != 'STANDALONE' or sum(u['main_task_id']==parent_id for u in snap.units.values()) != 1:
        raise ValueError('Invalid standalone task.')
    if parent['deadline_at_utc'] is not None and parent['deadline_at_utc'] <= snap.captured_at_utc:
        raise ValueError('Task deadline has elapsed.')
    if any(tid in edge for edge in snap.dependencies):
        raise ValueError('Task dependencies require manual restructuring.')
    if any(b['task_id']==tid and (b['has_activity'] or (b['is_locked'] and b['end_at_utc']>snap.captured_at_utc)) for b in snap.approved_blocks):
        raise ValueError('Task has protected calendar activity.')
    items = validate_items(items,unit['remaining_focus_minutes'])
    units, parents = dict(snap.units), dict(snap.parents)
    parents[parent_id] = dict(parent,task_kind='GROUP')
    ids = [tid]
    for i,item in enumerate(items):
        key = tid if i==0 else SYNTHETIC_BASE+i
        if i and key in units:
            raise ValueError('Synthetic identifier collision.')
        units[key] = dict(unit,task_id=key,unit_kind='SUBTASK',subtask_title=item['suggested_step_title'],remaining_focus_minutes=item['suggested_focus_minutes'])
        if i: ids.append(key)
    # Ordered steps; no external dependencies are rewritten.
    dependencies = tuple(snap.dependencies)+tuple(zip(ids,ids[1:]))
    return replace(snap,parents=freeze(parents),units=freeze(units),dependencies=dependencies),tuple(ids)


def load_split(user_id,rid,snap):
    if snap.user_id != user_id: raise PermissionError('Snapshot owner mismatch.')
    authorized=collect_authorized_history(user_id)
    h=authorized['history']
    if not authorized['access']['allowed'] or h['user_id']!=user_id: raise PermissionError('Access denied.')
    _, candidates, _=evaluate_smaller_evidence(h)
    tid=execute('SELECT target_task_id FROM recommendation_smaller_step_changes WHERE recommendation_id=:rid',{'rid':rid}).scalar_one()
    items=tuple(dict(r) for r in execute('SELECT step_order,suggested_step_title,suggested_focus_minutes FROM recommendation_smaller_step_items WHERE recommendation_id=:rid ORDER BY step_order',{'rid':rid}).mappings().all())
    evidence=tuple(execute('SELECT postponement_event_id FROM recommendation_postponement_evidence WHERE recommendation_id=:rid',{'rid':rid}).scalars().all())
    if len(evidence)<3 or not any(c['target_task_id']==tid and tuple(c['items'])==items and set(c['postponement_event_ids'])==set(evidence) for c in candidates):
        raise ValueError('Smaller-step evidence changed; regenerate.')
    if execute('SELECT COUNT(*) FROM work_sessions WHERE task_id=:tid',{'tid':tid}).scalar_one():
        raise ValueError('Task has existing study activity.')
    transformed,ids=split_snapshot(snap,tid,items)
    return transformed,ids,items


def validate_split_comparison(comparison,ids):
    before,after=comparison['baseline']['risks'],comparison['simulated']['risks']
    original=ids[0]
    if original not in before or set(after)!=set(before)|set(ids): raise ValueError('Unexpected task set.')
    if sum(after[i]['required_minutes'] for i in ids)!=before[original]['required_minutes']:
        raise ValueError('Projected workload changed.')
    if any(after[i]['unallocated_minutes'] or after[i]['state']!='ON_TRACK' for i in ids):
        raise ValueError('All smaller steps must fit safely before approval.')
    for tid,old in before.items():
        if tid==original: continue
        new=after[tid]
        if new['unallocated_minutes']>old['unallocated_minutes'] or new['state'] not in (old['state'],'ON_TRACK'):
            raise ValueError('Another task would be adversely affected.')


def stage_split(snap,ids,items):
    """Never commit. Original task ID remains valid for past calendar references."""
    transformed,expected=split_snapshot(snap,ids[0],items)
    if tuple(ids)!=expected: raise ValueError('Split identifiers changed.')
    tid=ids[0]; unit=snap.units[tid]; parent=unit['main_task_id']; now=snap.captured_at_utc
    params=dict(uid=snap.user_id,parent=parent,tid=tid,now=now,title=items[0]['suggested_step_title'],minutes=items[0]['suggested_focus_minutes'])
    if execute("UPDATE main_tasks SET task_kind='GROUP',updated_at_utc=:now WHERE main_task_id=:parent AND user_id=:uid AND task_kind='STANDALONE' AND deleted_at_utc IS NULL",params).rowcount!=1: raise ValueError('Parent changed.')
    if execute("UPDATE executable_tasks SET unit_kind='SUBTASK',subtask_title=:title,remaining_focus_minutes=:minutes,updated_at_utc=:now WHERE task_id=:tid AND main_task_id=:parent AND unit_kind='STANDALONE' AND progress_state='NOT_STARTED'",params).rowcount!=1: raise ValueError('Task changed.')
    mapping={}; previous=tid
    for key,item in zip(ids[1:],items[1:]):
        real=execute("""INSERT INTO executable_tasks (main_task_id,unit_kind,subtask_title,remaining_focus_minutes,difficulty,splitting_allowed,progress_state,created_at_utc,updated_at_utc) VALUES (:parent,'SUBTASK',:title,:minutes,:difficulty,:splitting,'NOT_STARTED',:created,:now)""",dict(params,title=item['suggested_step_title'],minutes=item['suggested_focus_minutes'],difficulty=unit['difficulty'],splitting=unit['splitting_allowed'],created=unit['created_at_utc'])).lastrowid
        if type(real) is not int or not 0<real<2**64: raise ValueError('Invalid new task identifier.')
        execute('INSERT INTO task_dependencies (predecessor_task_id,successor_task_id) VALUES (:a,:b)',dict(a=previous,b=real))
        mapping[key]=real; previous=real
    execute("UPDATE planning_periods SET input_revision=input_revision+1 WHERE user_id=:uid AND period_status IN ('DRAFT','ACTIVE')",params)
    return mapping
