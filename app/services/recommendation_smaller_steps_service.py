"""Advisory-only task breakdown from trusted, explicit postponement evidence."""
from collections import defaultdict
from datetime import datetime
from app.services.recommendation_readiness_service import evaluate_history_readiness


def analyze_smaller_steps(history, postponements, *, target_minutes=30):
    """Caller must enforce paid access and supply server-verified events.

    An event has event_id, user_id, task_id, postponed_at_utc and event_kind
    EXPLICIT_POSTPONEMENT. No inference from missed calendar blocks is allowed.
    """
    if type(target_minutes) is not int or not 15 <= target_minutes <= 60:
        raise ValueError('Target step duration must be 15 to 60 minutes.')
    if not evaluate_history_readiness(history)['global_ready']:
        return ()
    now = history['as_of_utc']
    user = history['user_id']
    tasks = {}
    for task in history['tasks']:
        tid = task['task_id']
        if tid in tasks and tasks[tid] != task:
            raise ValueError('Conflicting task evidence.')
        tasks[tid] = task
    events = {}
    for event in postponements:
        if event.get('user_id') != user or event.get('task_id') not in tasks:
            raise ValueError('Foreign postponement evidence.')
        if event.get('event_kind') != 'EXPLICIT_POSTPONEMENT':
            continue
        ident = event['event_id']
        if ident in events and events[ident] != event:
            raise ValueError('Conflicting postponement evidence.')
        events[ident] = event
    grouped = defaultdict(dict)
    for ident,event in events.items():
        tid = event['task_id']; at = event.get('postponed_at_utc')
        created = tasks[tid].get('created_at_utc')
        if not isinstance(at,datetime) or at.tzinfo is not None or not created or not created <= at <= now:
            continue
        # Count distinct recorded timestamps, not duplicated submissions.
        grouped[tid].setdefault(at, ident)
    started = {r['task_id'] for r in history['sessions']}
    results = []
    for tid,task in sorted(tasks.items()):
        minutes = task.get('remaining_focus_minutes')
        deadline = task.get('deadline_at_utc')
        if task.get('progress_state') != 'NOT_STARTED' or task.get('completed_at_utc') is not None or tid in started or task.get('unit_kind') != 'STANDALONE' or task.get('splitting_allowed') is not True:
            continue
        if deadline is not None and deadline <= now:
            continue
        if type(minutes) is not int or minutes < 2*target_minutes or len(grouped[tid]) < 3:
            continue
        count = (minutes + target_minutes - 1)//target_minutes
        if count > 100:
            continue
        base, extra = divmod(minutes,count)
        items = tuple(dict(step_order=i+1,suggested_step_title=f'Work segment {i+1}',suggested_focus_minutes=base+(i<extra)) for i in range(count))
        results.append(dict(recommendation_type='SMALLER_STEPS',target_task_id=tid,relevant_example_count=len(grouped[tid]),postponement_event_ids=tuple(grouped[tid].values()),items=items,reason='Repeated explicit postponements suggest trying smaller work segments.',limitation='Editable generic segments, not semantic subtasks. Dependency, lock and scheduling feasibility require validation before application.'))
    return tuple(results)
