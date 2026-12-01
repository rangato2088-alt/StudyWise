"""Internal readiness evaluation; no writes or recommendation generation."""
from collections import defaultdict, Counter
from datetime import timedelta


def comparable_key(row):
    # Exact type, custom type name, unit kind and difficulty; never pool unlike work.
    if any(row.get(k) is None for k in ('task_type_id', 'unit_kind', 'difficulty')):
        return None
    if row['task_type_id'] == 8 and not row.get('other_task_type_name'):
        return None
    return (row['task_type_id'], row.get('other_task_type_name'),
            row['unit_kind'], row['difficulty'])


def evaluate_history_readiness(history, *, min_days=14, min_dates=5, min_sessions=10):
    """Evaluate only trusted collector output; caller must enforce paid access."""
    if any(type(n) is not int or n < 1 for n in (min_days,min_dates,min_sessions)):
        raise ValueError('Readiness thresholds must be positive integers.')
    sessions = history['sessions']
    now = history['as_of_utc']
    earliest = min((r['opened_at_utc'] for r in sessions), default=now)
    elapsed = max(0, (now-earliest)//timedelta(days=1))
    dates = len({r['local_start_date'] for r in sessions})
    count = len({r['session_id'] for r in sessions})
    global_ready = elapsed >= min_days and dates >= min_dates and count >= min_sessions
    windows = defaultdict(lambda: defaultdict(set))
    by_task = defaultdict(list)
    for r in sessions:
        by_task[r['task_id']].append(r)
        key = comparable_key(r)
        if key is not None:
            windows[key][r['local_start_hour']//6].add(r['session_id'])
    # Second-largest window count ensures two windows meet the minimum.
    time_count = max((sorted(map(len,v.values()), reverse=True)[1]
                      for v in windows.values() if len(v)>=2), default=0)
    duration = defaultdict(set)
    earlier = defaultdict(set)
    for task in history['tasks']:
        key = comparable_key(task)
        tid = task['task_id']
        completed = task.get('completed_at_utc')
        if key is None or task.get('progress_state') != 'COMPLETED' or not completed or completed > now:
            continue
        logs = by_task[tid]
        if not logs or any(comparable_key(r)!=key for r in logs):
            continue
        if not any(r.get('outcome')=='COMPLETED' and r.get('remaining_work_minutes_after')==0 and r['closed_at_utc']<=completed for r in logs):
            continue
        if any(r['closed_at_utc']>completed for r in logs):
            continue
        duration[key].add(tid)
        if task.get('deadline_at_utc') is not None:
            earlier[key].add(tid)
    duration_count = max(map(len,duration.values()), default=0)
    earlier_count = max(map(len,earlier.values()), default=0)
    period_count = len({p['period_id'] for p in history['completed_periods']})
    def gate(n, minimum, reason):
        return {'relevant_example_count':n,'type_ready':global_ready and n>=minimum,
                'reason': 'Global history requirements not met.' if not global_ready else reason if n<minimum else 'Minimum relevant evidence met; feasibility still required.'}
    types = {
        'WORK_TIME':gate(time_count,3,'Need three comparable sessions in each of two six-hour windows.'),
        'DURATION':gate(duration_count,5,'Need five comparable verified completed tasks.'),
        'PERCENTAGE':gate(period_count,1,'Need one completed planning period.'),
        'EARLIER_START':gate(earlier_count,3,'Need three comparable verified completed tasks with deadlines.'),
        'SMALLER_STEPS':gate(0,3,'Explicit postponement evidence is not collected yet.'),
    }
    return {'user_id':history['user_id'],'evaluated_at_utc':now,
            'history_start_date':history['history_start_date'], 'history_end_date':history['history_end_date'],
            'elapsed_eligible_days':elapsed,'distinct_active_dates':dates,'verified_work_session_count':count,
            'global_ready':global_ready,'types':types}


def evaluate_recommendation_readiness(user_id):
    from app.services.recommendation_access_service import collect_authorized_history
    authorized = collect_authorized_history(user_id)
    from app.services.recommendation_smaller_persistence_service import evaluate_smaller_evidence
    readiness, _, _ = evaluate_smaller_evidence(authorized['history'])
    return {'access':authorized['access'], 'readiness':readiness}
