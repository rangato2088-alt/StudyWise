"""Read-only premium allocation comparison using trusted history and snapshots."""
from dataclasses import replace
from app.services.recommendation_readiness_service import evaluate_history_readiness

PERCENTAGES = (70, 80, 90, 100)
RISK = {'ON_TRACK': 0, 'UNRESOLVED': 1, 'AT_RISK': 2, 'OVERDUE': 3}


def project(snapshot):
    from app.services.what_if_engine_service import simulate_snapshot
    from app.services.what_if_comparison_service import analyze_projection
    return analyze_projection(simulate_snapshot(snapshot))


def analyze_percentage(history, snapshot):
    """Internal only: caller must enforce entitlement and obtain owned fresh snapshot.
    Existing what-if edits are deliberately excluded. Never writes or commits.
    """
    if history['user_id'] != snapshot.user_id:
        raise ValueError('Snapshot owner mismatch.')
    if not evaluate_history_readiness(history)['types']['PERCENTAGE']['type_ready']:
        return None
    current = snapshot.period['allocation_percent']
    if current not in PERCENTAGES:
        raise ValueError('Invalid current allocation.')
    options = {}
    for percent in PERCENTAGES:
        adjustments = {k: () for k in ('allocation','availability','workload','hypothetical_tasks','missed_blocks')}
        adjustments['allocation'] = ({'proposed_allocation_percent': percent},)
        try:
            result = project(replace(snapshot, adjustments=adjustments))
        except ValueError as error:
            options[percent] = {'valid': False, 'reason': str(error)}
            continue
        m = result['metrics']
        options[percent] = {'valid': True, 'metrics': m, 'risks': result['risks']}
    base = options[current]
    if not base['valid']:
        return {'recommended_percent': None, 'current_percent': current, 'options': options, 'reason': 'Current projection unavailable.'}
    def safe(option):
        if not option['valid'] or set(option['risks']) != set(base['risks']):
            return False
        for tid, old in base['risks'].items():
            new = option['risks'][tid]
            # Different unresolved/risk states are not interchangeable.
            if new['state'] != old['state'] and new['state'] != 'ON_TRACK':
                return False
            if new['unallocated_minutes'] > old['unallocated_minutes']:
                return False
        return option['metrics']['unscheduled_focus_minutes'] <= base['metrics']['unscheduled_focus_minutes']
    def score(percent):
        option = options[percent]; m = option['metrics']
        return (m['unscheduled_focus_minutes'], sum(RISK[r['state']] for r in option['risks'].values()),
                m['projected_reserve_booked_minutes'], -m['projected_reserve_remaining_minutes'], abs(percent-current))
    candidates = [p for p in PERCENTAGES if safe(options[p])]
    best = min(candidates, key=score) if candidates else current
    if not base['risks'] or base['metrics']['total_available_minutes'] == 0:
        best = current
    return {'current_percent': current, 'recommended_percent': best if best != current else None,
            'options': options, 'period_id': snapshot.period_id, 'input_revision': snapshot.input_revision,
            'period_evidence_ids': tuple(sorted({p['period_id'] for p in history['completed_periods']})),
            'capacity_mode': 'PROJECTED_ONLY', 'reason': 'Compare workload and risk before unused reserve.'}
