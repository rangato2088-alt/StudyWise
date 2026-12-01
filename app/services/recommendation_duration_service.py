"""Internal duration estimates from comparable completed task evidence; no writes."""
from collections import defaultdict
from fractions import Fraction
from statistics import median
from math import ceil
from app.services.recommendation_readiness_service import comparable_key, evaluate_history_readiness


def analyze_duration(history):
    """Return candidate estimates for untouched tasks, not approved workload edits.
    Caller enforces access and obtains a fresh owned snapshot before application.
    """
    sessions = {}
    for row in history['sessions']:
        sid = row['session_id']
        if sid in sessions and sessions[sid] != row:
            raise ValueError('Conflicting session evidence.')
        sessions[sid] = row
    tasks = {}
    for row in history['tasks']:
        tid = row['task_id']
        if tid in tasks and tasks[tid] != row:
            raise ValueError('Conflicting task evidence.')
        tasks[tid] = row
    h = dict(history, sessions=tuple(sessions.values()), tasks=tuple(tasks.values()))
    if not evaluate_history_readiness(h)['types']['DURATION']['type_ready']:
        return ()
    now = h['as_of_utc']
    by_task = defaultdict(list)
    for row in sessions.values():
        by_task[row['task_id']].append(row)
    groups = defaultdict(list)
    for tid, task in tasks.items():
        key = comparable_key(task)
        completed = task.get('completed_at_utc')
        if key is None or task.get('progress_state') != 'COMPLETED' or not completed or completed > now:
            continue
        if task.get('remaining_focus_minutes') != 0:
            continue
        logs = sorted(by_task[tid], key=lambda r: (r['opened_at_utc'], r['session_id']))
        if not logs or any(comparable_key(r) != key or not task['created_at_utc'] <= r['opened_at_utc'] < r['closed_at_utc'] <= completed
                           or type(r.get('actual_study_minutes')) is not int or r['actual_study_minutes'] <= 0
                           or r['actual_study_minutes'] * 60 > (r['closed_at_utc']-r['opened_at_utc']).total_seconds()
                           or r.get('outcome') not in ('COMPLETED','PARTIAL','NOT_COMPLETED') for r in logs):
            continue
        if any(a['closed_at_utc'] > b['opened_at_utc'] for a,b in zip(logs,logs[1:])):
            continue
        if logs[-1]['outcome'] != 'COMPLETED' or logs[-1].get('remaining_work_minutes_after') != 0:
            continue
        if any(r['outcome']=='COMPLETED' or r.get('remaining_work_minutes_after') == 0 for r in logs[:-1]):
            continue
        groups[key].append((tid, sum(r['actual_study_minutes'] for r in logs), tuple(r['work_log_id'] for r in logs)))
    results = []
    for tid, task in sorted(tasks.items()):
        current = task.get('remaining_focus_minutes')
        key = comparable_key(task)
        if key is None or task.get('progress_state') != 'NOT_STARTED' or task.get('completed_at_utc') is not None or by_task[tid] or type(current) is not int or not 0 < current <= 4294967295:
            continue
        if task.get('deadline_at_utc') is not None and task['deadline_at_utc'] <= now:
            continue
        examples = groups[key]
        if len(examples) < 5:
            continue
        estimate = ceil(median([Fraction(x[1]) for x in examples]))
        # Avoid minor changes and unsafe reductions when history may be incomplete.
        if estimate > 4294967295 or estimate <= current or estimate-current < max(10, ceil(Fraction(current,5))):
            continue
        results.append({'recommendation_type':'DURATION','task_id':tid,'current_remaining_focus_minutes':current,
                        'proposed_remaining_focus_minutes':estimate,'comparable_key':key,
                        'relevant_example_count':len(examples),'completed_task_ids':tuple(sorted(x[0] for x in examples)),
                        'work_log_ids':tuple(sorted({i for x in examples for i in x[2]})),
                        'history_start_date':h['history_start_date'],'history_end_date':h['history_end_date'],
                        'reason':'Median recorded focus minutes for comparable completed tasks exceed the current estimate.',
                        'limitation':'Recorded focus only; missing or excluded sessions and prior progress edits may bias estimates. Calendar feasibility and untouched status require revalidation.'})
    return tuple(results)
