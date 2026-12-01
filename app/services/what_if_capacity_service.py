"""Read-only projected availability and capacity for what-if scenarios."""
from datetime import timedelta
from app.algorithms.focus_capacity import FocusCapacityCalculator
from app.services.focus_capacity_service import DeadlineFocusCapacityProvider
from app.services.planning_period_service import validate_allocation


def merge_intervals(intervals):
    merged = []
    for start, end in sorted(intervals):
        if end <= start:
            raise ValueError('Invalid availability interval.')
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    return tuple(merged)


def subtract_intervals(intervals, exclusions):
    result = list(merge_intervals(intervals))
    for start, end in merge_intervals(exclusions):
        remaining = []
        for left, right in result:
            if right <= start or left >= end:
                remaining.append((left, right))
            else:
                if left < start:
                    remaining.append((left, start))
                if end < right:
                    remaining.append((end, right))
        result = remaining
    return tuple(result)


def duration(intervals):
    return sum(int((end-start).total_seconds() // 60) for start, end in intervals)


def minute_ceiling(value):
    rounded = value.replace(second=0, microsecond=0)
    return rounded if rounded == value else rounded + timedelta(minutes=1)


def future_intervals(intervals, now):
    # Round inward to ensure no past or partial-minute capacity is promised.
    result = []
    for start, end in merge_intervals(intervals):
        start = minute_ceiling(max(start, now))
        end = end.replace(second=0, microsecond=0)
        if start < end:
            result.append((start, end))
    return merge_intervals(result)


def missed_intervals(snapshot):
    """Validate selections against the current immutable calendar."""
    blocks = {b['approved_block_id']: b for b in snapshot.approved_blocks}
    seen = set()
    intervals = []
    for row in snapshot.adjustments['missed_blocks']:
        bid = row['approved_block_id']
        block = blocks.get(bid)
        if bid in seen or block is None or snapshot.active_version is None:
            raise ValueError('Missing or duplicate simulated missed session.')
        seen.add(bid)
        if block['version_id'] != snapshot.base_version_id or block['block_kind'] != 'STUDY':
            raise ValueError('Missed session must belong to the active study calendar.')
        if block['start_at_utc'] <= snapshot.captured_at_utc or block['has_activity']:
            raise ValueError('Missed session is elapsed or already used.')
        if block['is_locked']:
            raise ValueError('Missed session conflicts with a student lock.')
        unit = snapshot.units.get(block['task_id'])
        if unit is None or unit['progress_state'] == 'COMPLETED':
            raise ValueError('Missed session task is no longer pending.')
        start, end = block['start_at_utc'], block['end_at_utc']
        if end <= start:
            raise ValueError('Invalid missed session interval.')
        # Round outward so a partial minute cannot be rebooked.
        intervals.append((start.replace(second=0, microsecond=0), minute_ceiling(end)))
    return merge_intervals(intervals)


def build_scenario_capacity(snapshot, *, apply_adjustments=True):
    """Return projected providers, not ledger-backed capacity for approval.

    Existing ledger segments are never changed or reclassified here.
    The projected percentage is applied to remaining effective availability.
    """
    now = snapshot.captured_at_utc
    original = future_intervals([(r['start_at_utc'], r['end_at_utc'])
                                 for r in snapshot.availability], now)
    # Never promise the remainder of a currently running calendar window.
    # This is a read-only exclusion, applied identically to both projections.
    ongoing = tuple((minute_ceiling(now), minute_ceiling(b['end_at_utc']))
        for b in snapshot.approved_blocks
        if b['block_kind'] in ('STUDY', 'BREAK')
        and b['start_at_utc'] <= now < b['end_at_utc']
        and minute_ceiling(now) < minute_ceiling(b['end_at_utc']))
    original = subtract_intervals(original, ongoing)
    percent = snapshot.period['allocation_percent']
    validate_allocation(percent)
    proposed_percent = percent
    additions, removals = [], []
    if apply_adjustments:
        allocation = snapshot.adjustments['allocation']
        if len(allocation) > 1:
            raise ValueError('Multiple allocation adjustments.')
        if allocation:
            proposed_percent = allocation[0]['proposed_allocation_percent']
            validate_allocation(proposed_percent)
        seen = []
        for row in snapshot.adjustments['availability']:
            start, end = row['start_at_utc'], row['end_at_utc']
            if start < now or end <= start:
                raise ValueError('Scenario availability adjustment has expired or is invalid.')
            if start.second or start.microsecond or end.second or end.microsecond:
                raise ValueError('Scenario availability requires whole minutes.')
            if any(start < b and end > a for a,b in seen):
                raise ValueError('Overlapping scenario availability adjustments.')
            seen.append((start,end))
            if row['adjustment_kind'] == 'ADD':
                additions.append((start,end))
            elif row['adjustment_kind'] == 'REMOVE':
                removals.append((start,end))
            else:
                raise ValueError('Invalid scenario availability adjustment.')
    available_before_missed = subtract_intervals(merge_intervals((*original,*additions)), removals)
    available_before_missed = subtract_intervals(available_before_missed, ongoing)
    missed = missed_intervals(snapshot) if apply_adjustments else ()
    effective = subtract_intervals(available_before_missed, missed)
    # A simulation must not silently remove a future student lock.
    for block in snapshot.locked_blocks:
        if not any(a <= block['start_at_utc'] and block['end_at_utc'] <= b for a,b in effective):
            raise ValueError('Projected availability conflicts with a student lock.')
    pattern = FocusCapacityCalculator.get_pattern(snapshot.preferences['study_style'],
                    bool(snapshot.preferences['temporary_25_5_trial']))
    if pattern is None:
        raise ValueError('Select a study style before simulation.')
    baseline = DeadlineFocusCapacityProvider(original, percent, pattern, now=now)
    projected = DeadlineFocusCapacityProvider(effective, proposed_percent, pattern, now=now)
    return {'baseline_provider': baseline, 'provider': projected,
            'baseline_intervals': original, 'effective_intervals': effective,
            'baseline_allocation_percent': percent, 'allocation_percent': proposed_percent,
            'added_minutes': duration(subtract_intervals(effective, original)),
            'removed_minutes': duration(subtract_intervals(original, effective)),
            'baseline_capacity': baseline.get_summary(), 'capacity': projected.get_summary(),
            'missed_intervals': missed,
            'missed_removed_minutes': duration(subtract_intervals(available_before_missed, effective)),
            'capacity_mode': 'PROJECTED_ONLY'}
