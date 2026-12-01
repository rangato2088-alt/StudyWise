"""Read-only integrated what-if scheduling using projected capacity."""
from app.algorithms.scheduling_engine import ScheduledBlock
from app.algorithms.retained_session_reconciler import RetainedSessionReconciler
from app.algorithms.repeated_recovery_engine import RepeatedRecoveryEngine
from app.services.what_if_capacity_service import build_scenario_capacity
from app.services.what_if_foundation_service import build_scenario_foundation
from app.services.what_if_snapshot_service import capture_scenario_snapshot
from app.services.recovery_orchestration_service import get_protected_items, STRATEGIES


def simulate_snapshot(snapshot, *, apply_adjustments=True, placement_guard=None):
    if snapshot.pending_activity_count:
        raise ValueError('Resolve pending study activity before simulation.')
    now = snapshot.captured_at_utc
    for row in snapshot.approved_blocks:
        if row['block_kind'] in ('STUDY', 'BREAK') and row['end_at_utc'] > now:
            if row['has_activity'] and not row.get('activity_reviewed', False):
                raise ValueError('Previously used future or current sessions require verified progress review.')
            if row['start_at_utc'] > now and row['has_activity'] and row['is_locked']:
                raise ValueError('Previously used future session conflicts with a student lock.')
    capacity = build_scenario_capacity(snapshot, apply_adjustments=apply_adjustments)
    provider = capacity['provider']
    foundation = build_scenario_foundation(snapshot, provider,
        apply_workload=apply_adjustments, apply_hypothetical=apply_adjustments)
    items = []
    locked = []
    for row in snapshot.approved_blocks:
        if row['start_at_utc'] <= now or row['block_kind'] not in ('STUDY','BREAK'):
            continue
        block = ScheduledBlock(kind=row['block_kind'], start=row['start_at_utc'],
                               end=row['end_at_utc'], task_id=row['task_id'])
        item = {'approved_block_id': row['approved_block_id'], 'block': block,
                'capacity_kind': row['original_capacity_kind'],
                'is_locked': row['is_locked'], 'has_activity': row['has_activity']}
        items.append(item)
        if item['is_locked']:
            locked.append(block)
    reconciler = RetainedSessionReconciler(foundation, provider)
    retained = reconciler.reconcile(items)
    if retained.conflicts:
        raise ValueError('Projected capacity or workload conflicts with a student lock.')
    protected = reconciler.reconcile(get_protected_items(foundation, retained.retained))
    if protected.conflicts:
        raise ValueError('Projected scheduling conflicts with protected sessions.')
    candidates, attempts = [], []
    for label, group in [('PRESERVE_EXISTING', retained.retained), ('REARRANGE', protected.retained)]:
        for strategy in STRATEGIES:
            try:
                result = RepeatedRecoveryEngine(foundation, provider, group, strategy).generate()
                if any(block not in result.schedule.blocks for block in locked):
                    raise ValueError('Student lock was not preserved.')
                if placement_guard is not None:
                    placement_guard(result)
                # These are projected bookings, never actual ledger events.
                reserve = result.retained_reserve_minutes + result.additional_reserve_minutes
                quality = (result.unallocated_focus_minutes,
                           sum(v > 0 for v in result.schedule.remaining_minutes.values()),
                           reserve,
                           sum(i['block'] not in result.schedule.blocks for i in items),
                           result.schedule.total_break_minutes)
                candidates.append((quality, label, strategy, result))
                attempts.append((label, strategy, 'VALID'))
            except ValueError as error:
                attempts.append((label, strategy, str(error)))
    if not candidates:
        raise ValueError('No valid projected schedule: ' + '; '.join(a[2] for a in attempts))
    _, label, strategy, best = min(candidates, key=lambda c: c[0])
    schedule = best.schedule
    sessions = []
    for block, kind in best.block_provenance:
        unit = foundation['units'].get(block.task_id)
        title = 'Suggested break'
        if unit is not None:
            title = foundation['parents'][unit.main_task_id].title
            if unit.subtask_title:
                title += ' / ' + unit.subtask_title
        sessions.append({'kind': block.kind, 'task_id': block.task_id, 'title': title,
            'hypothetical_task_id': foundation['hypothetical_task_ids'].get(block.task_id),
            'start_at_utc': block.start, 'end_at_utc': block.end,
            'duration_minutes': block.minutes, 'projected_capacity_kind': kind,
            'locked': block in locked})
    return {'scenario_id': snapshot.scenario_id, 'period_id': snapshot.period_id,
        'input_revision': snapshot.input_revision, 'base_version_id': snapshot.base_version_id,
        'generated_at_utc': now, 'capacity_mode': 'PROJECTED_ONLY',
        'capacity': capacity, 'foundation': foundation, 'schedule': schedule,
        'block_provenance': best.block_provenance, 'sessions': tuple(sessions),
        'selected_strategy': strategy, 'placement_strategy': label, 'attempts': tuple(attempts),
        'scheduled_focus_minutes': schedule.total_focus_minutes,
        'scheduled_break_minutes': schedule.total_break_minutes,
        'unscheduled_focus_minutes': best.unallocated_focus_minutes,
        'projected_reserve_booked_minutes': best.retained_reserve_minutes + best.additional_reserve_minutes,
        'projected_reserve_remaining_minutes': best.remaining_reserve_minutes,
        'total_remaining_focus_minutes': foundation['total_remaining_focus_minutes']}


def generate_scenario_preview(user_id, scenario_id):
    """Standalone read transaction; never call with uncommitted changes."""
    return simulate_snapshot(capture_scenario_snapshot(user_id, scenario_id))
