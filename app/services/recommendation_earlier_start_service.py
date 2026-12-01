"""Read-only earlier-start candidates; caller enforces access and feasibility."""
from collections import defaultdict
from datetime import timedelta
from statistics import median
from app.services.recommendation_readiness_service import comparable_key, evaluate_history_readiness


def unique(rows, key):
    result = {}
    for row in rows:
        ident = row[key]
        if ident in result and result[ident] != row:
            raise ValueError('Conflicting historical evidence.')
        result[ident] = row
    return result


def analyze_earlier_start(history, planned_starts, available_intervals):
    """Inputs are trusted owned UTC calendar evidence, not client-provided data.
    Returns advisory candidates only; dependencies and locks need fresh validation.
    """
    sessions = unique(history['sessions'], 'session_id')
    tasks = unique(history['tasks'], 'task_id')
    h = dict(history, sessions=tuple(sessions.values()), tasks=tuple(tasks.values()))
    if not evaluate_history_readiness(h)['types']['EARLIER_START']['type_ready']:
        return ()
    now = h['as_of_utc']
    windows = sorted(available_intervals)
    if any(a >= b for a,b in windows):
        raise ValueError('Invalid availability interval.')
    by_task = defaultdict(list)
    for row in sessions.values():
        by_task[row['task_id']].append(row)
    groups = defaultdict(list)
    for tid, task in tasks.items():
        key = comparable_key(task)
        end = task.get('completed_at_utc')
        deadline = task.get('deadline_at_utc')
        created = task.get('created_at_utc')
        if key is None or task.get('progress_state') != 'COMPLETED' or task.get('remaining_focus_minutes') != 0 or not end or not deadline or not created or end > now or deadline > now:
            continue
        logs = sorted(by_task[tid], key=lambda r:r['opened_at_utc'])
        if not logs or any(comparable_key(r)!=key or not created <= r['opened_at_utc'] < r['closed_at_utc'] <= end for r in logs):
            continue
        if any(a['closed_at_utc'] > b['opened_at_utc'] for a,b in zip(logs,logs[1:])):
            continue
        if logs[-1].get('outcome') != 'COMPLETED' or logs[-1].get('remaining_work_minutes_after') != 0 or any(r.get('outcome')=='COMPLETED' for r in logs[:-1]):
            continue
        # Calendar elapsed time, not continuous focus time; add a one-day buffer.
        groups[key].append((tid,end-logs[0]['opened_at_utc'], end >= deadline-timedelta(days=1), tuple(r['work_log_id'] for r in logs)))
    results = []
    for tid, task in sorted(tasks.items()):
        deadline = task.get('deadline_at_utc')
        current = planned_starts.get(tid)
        minutes = task.get('remaining_focus_minutes')
        if task.get('progress_state')!='NOT_STARTED' or task.get('completed_at_utc') is not None or by_task[tid] or not deadline or not current or not now < current < deadline or type(minutes) is not int or minutes <= 0:
            continue
        examples = groups[comparable_key(task)]
        if len(examples)<3 or sum(x[2] for x in examples)<2:
            continue
        lead = median([x[1] for x in examples])+timedelta(days=1)
        target = deadline-lead
        if target >= current:
            continue
        # Latest available whole-minute start at or before target, with room for an initial session.
        earliest = now.replace(second=0,microsecond=0)+timedelta(minutes=1)
        length = timedelta(minutes=min(minutes,25) if task.get('splitting_allowed') is True else minutes)
        candidates=[]
        for a,b in windows:
            start=min(target,b-length).replace(second=0,microsecond=0)
            if start >= max(a,earliest,task.get('created_at_utc') or earliest) and start < current and start+length <= min(b,deadline):
                candidates.append(start)
        if not candidates:
            continue
        results.append(dict(recommendation_type='EARLIER_START',task_id=tid,current_start_at_utc=current,proposed_start_at_utc=max(candidates),relevant_example_count=len(examples),completed_task_ids=tuple(sorted(x[0] for x in examples)),work_log_ids=tuple(sorted({i for x in examples for i in x[3]})),reason='Comparable tasks finished close to or after their recorded deadlines.',limitation='Recorded deadlines and observed elapsed history may differ from original plans. Full calendar feasibility is not yet established.'))
    return tuple(results)
