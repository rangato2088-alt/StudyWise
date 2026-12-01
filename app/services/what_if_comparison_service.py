"""Read-only comparison of two projections from the same academic snapshot."""
from copy import copy
from app.services.focus_capacity_service import CapacityWindow
from app.algorithms.continuous_deadline_risk_analyzer import ContinuousDeadlineRiskAnalyzer
from app.services.what_if_engine_service import simulate_snapshot
from app.services.what_if_snapshot_service import capture_scenario_snapshot


def analyze_projection(result):
    foundation = result['foundation']
    provider = copy(result['capacity']['provider'])
    provider.normal_windows = sorted([CapacityWindow(w.start, w.end, "NORMAL") for w in (*provider.normal_windows, *provider.reserve_windows)], key=lambda w: w.start)
    provider.reserve_windows = []
    provider._cache = {}
    locked = tuple(b for b, _ in result['block_provenance'] if any(s['locked'] and s['start_at_utc'] == b.start and s['end_at_utc'] == b.end and s['task_id'] == b.task_id for s in result['sessions']))
    risks = ContinuousDeadlineRiskAnalyzer(foundation=foundation, capacity_provider=provider,
        schedule=result['schedule'], locked_blocks=locked).analyze()
    counts = dict.fromkeys(('ON_TRACK','AT_RISK','OVERDUE','UNRESOLVED'), 0)
    rows = {}
    for risk in risks:
        task_id = risk.task_id
        unit = foundation['units'][task_id]
        parent = foundation['parents'][unit.main_task_id]
        counts[risk.warning_level] += 1
        rows[task_id] = {'task_id': task_id, 'title': parent.title + (' / ' + unit.subtask_title if unit.subtask_title else ''),
            'hypothetical_task_id': foundation['hypothetical_task_ids'].get(task_id),
            'state': risk.warning_level, 'deadline_at_utc': risk.deadline,
            'required_minutes': risk.required_minutes, 'usable_minutes_before_deadline': provider(risk.deadline),
            'unallocated_minutes': result['schedule'].remaining_minutes[task_id],
            'reason': risk.reason, 'recommended_action': risk.recommended_action}
    metrics = {k: result[k] for k in ('total_remaining_focus_minutes','scheduled_focus_minutes','scheduled_break_minutes','unscheduled_focus_minutes','projected_reserve_booked_minutes','projected_reserve_remaining_minutes')}
    metrics.update({k: result['capacity']['capacity'][k] for k in ('total_available_minutes','normal_minutes','reserve_minutes')})
    return {'metrics': metrics, 'risk_counts': counts, 'risks': rows, 'sessions': result['sessions']}


def compare_placements(before, after):
    def key(row):
        return tuple(row[k] for k in ('kind','task_id','start_at_utc','end_at_utc','projected_capacity_kind'))
    old, new = {key(r): r for r in before}, {key(r): r for r in after}
    counts = dict.fromkeys(('KEEP','ADD','REMOVE'), 0)
    changes = []
    for k in sorted(old.keys() | new.keys(), key=lambda k: (k[2],k[3],k[0],k[1] or 0,k[4])):
        a, b = old.get(k), new.get(k)
        kind = 'ADD' if a is None else 'REMOVE' if b is None else 'KEEP'
        if a is not None and a['locked'] and (b is None or not b['locked']):
            raise ValueError('Comparison detected a changed student lock.')
        counts[kind] += 1
        changes.append({'kind':kind,'before':a,'after':b})
    return tuple(changes), counts


def compare_snapshot(snapshot, *, placement_guard=None, simulated_snapshot=None):
    baseline = simulate_snapshot(snapshot, apply_adjustments=False)
    projected = snapshot if simulated_snapshot is None else simulated_snapshot
    simulated = (simulate_snapshot(projected, placement_guard=placement_guard)
                 if placement_guard is not None else simulate_snapshot(projected))
    before, after = analyze_projection(baseline), analyze_projection(simulated)
    changes = []
    for task_id in sorted(set(before['risks']) | set(after['risks'])):
        old, new = before['risks'].get(task_id), after['risks'].get(task_id)
        changes.append({'task_id': task_id, 'before': old, 'after': new,
            'status': 'NEW_TASK' if old is None else 'REMOVED_TASK' if new is None else 'STATE_CHANGED' if old['state'] != new['state'] else 'SAME_STATE',
            'unallocated_delta': new['unallocated_minutes'] - old['unallocated_minutes'] if old is not None and new is not None else None})
    approved = tuple({'kind': r['block_kind'], 'task_id': r['task_id'],
        'start_at_utc': r['start_at_utc'], 'end_at_utc': r['end_at_utc'],
        'projected_capacity_kind': r['original_capacity_kind'], 'locked': r['is_locked']}
        for r in snapshot.approved_blocks if r['start_at_utc'] > snapshot.captured_at_utc and r['block_kind'] in ('STUDY','BREAK'))
    calendar_changes, calendar_counts = compare_placements(approved, after['sessions'])
    baseline_changes, baseline_counts = compare_placements(before['sessions'], after['sessions'])
    return {'scenario_id': snapshot.scenario_id, 'period_id': snapshot.period_id,
        'input_revision': snapshot.input_revision, 'base_version_id': snapshot.base_version_id,
        'generated_at_utc': snapshot.captured_at_utc, 'capacity_mode': 'PROJECTED_ONLY',
        'baseline': before, 'simulated': after,
        'input_summary': {'before_allocation': baseline['capacity']['allocation_percent'],
            'after_allocation': simulated['capacity']['allocation_percent'],
            'counts': {k: len(v) for k,v in projected.adjustments.items() if k in ('allocation','availability','workload','hypothetical_tasks','missed_blocks')}},
        'metric_deltas': {k: after['metrics'][k] - v for k,v in before['metrics'].items()},
        'risk_changes': tuple(changes), 'approved_future_blocks': approved,
        'calendar_changes': tuple(calendar_changes), 'calendar_change_counts': calendar_counts,
        'baseline_changes': tuple(baseline_changes), 'baseline_change_counts': baseline_counts}


def generate_scenario_comparison(user_id, scenario_id):
    return compare_snapshot(capture_scenario_snapshot(user_id, scenario_id))
