"""Immutable, database-independent input snapshots for scenario simulation."""
from dataclasses import dataclass
from types import MappingProxyType
from collections.abc import Mapping

from app.extensions import db
from app.services.reviewed_session_service import load_reviewed_block_ids
from app.services.schedule_persistence_service import execute, utc_now
from app.services.what_if_scenario_service import (
    lock_owned_scenario, validate_editable_scenario,
)


def freeze(value):
    if isinstance(value, Mapping):
        return MappingProxyType({key: freeze(item) for key, item in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(freeze(item) for item in value)
    if isinstance(value, (set, frozenset)):
        return frozenset(freeze(item) for item in value)
    return value


def rows(sql, params):
    return [dict(row) for row in execute(sql, params).mappings().all()]


@dataclass(frozen=True)
class ScenarioSnapshot:
    user_id: int
    scenario_id: int
    period_id: int
    captured_at_utc: object
    period: Mapping
    scenario: Mapping
    preferences: Mapping
    parents: Mapping
    units: Mapping
    dependencies: tuple
    availability: tuple
    adjustments: Mapping
    active_version: Mapping | None
    approved_blocks: tuple
    capacity_segments: tuple
    pending_activity_count: int

    @property
    def input_revision(self):
        return self.period['input_revision']

    @property
    def base_version_id(self):
        return None if self.active_version is None else self.active_version['version_id']

    @property
    def locked_blocks(self):
        return tuple(row for row in self.approved_blocks
                     if row['is_locked'] and row['start_at_utc'] > self.captured_at_utc)

    @property
    def total_remaining_focus_minutes(self):
        return sum(row['remaining_focus_minutes'] for row in self.units.values()
                   if row['progress_state'] != 'COMPLETED')


def load_locked_snapshot(user_id, scenario_id):
    """Caller owns transaction; acquire student/period/scenario locks first.

    Current locking reads avoid reusing an older MySQL consistent-read snapshot.
    This function never writes, commits or rolls back.
    """
    period, scenario = lock_owned_scenario(user_id, scenario_id)
    validate_editable_scenario(scenario)
    now = utc_now()
    params = {'user_id': user_id, 'period_id': period['period_id'],
              'scenario_id': scenario_id}
    preferences = rows('''SELECT * FROM user_preferences
        WHERE user_id = :user_id FOR UPDATE''', params)
    if len(preferences) != 1:
        raise ValueError('Study preferences are unavailable.')
    parents_all = rows('''SELECT * FROM main_tasks
        WHERE user_id = :user_id ORDER BY main_task_id FOR UPDATE''', params)
    units_all = rows('''SELECT et.* FROM executable_tasks et
        JOIN main_tasks mt ON mt.main_task_id = et.main_task_id
        WHERE mt.user_id = :user_id ORDER BY et.task_id FOR UPDATE''', params)
    parents = {r['main_task_id']: r for r in parents_all if r['deleted_at_utc'] is None}
    owned = {r['task_id'] for r in units_all}
    units = {r['task_id']: r for r in units_all if r['main_task_id'] in parents}
    dependencies = rows('''SELECT td.* FROM task_dependencies td
        JOIN executable_tasks p ON p.task_id = td.predecessor_task_id
        JOIN main_tasks pm ON pm.main_task_id = p.main_task_id
        JOIN executable_tasks s ON s.task_id = td.successor_task_id
        JOIN main_tasks sm ON sm.main_task_id = s.main_task_id
        WHERE pm.user_id = :user_id OR sm.user_id = :user_id
        ORDER BY td.predecessor_task_id, td.successor_task_id FOR UPDATE''', params)
    edges = []
    for row in dependencies:
        p, s = row['predecessor_task_id'], row['successor_task_id']
        if p not in owned or s not in owned:
            raise ValueError('Invalid cross-student dependency detected.')
        if p not in units and s in units:
            raise ValueError('An active task depends on a deleted task.')
        if p in units and s in units:
            edges.append((p, s))
    availability = rows('''SELECT ao.* FROM availability_occurrences ao
        JOIN availability_rules ar ON ar.availability_rule_id = ao.availability_rule_id
        WHERE ar.period_id = :period_id AND ar.is_enabled = TRUE
        ORDER BY ao.start_at_utc, ao.end_at_utc, ao.occurrence_id FOR UPDATE''', params)
    adjustments = {}
    for key, table, order in (
        ('allocation','scenario_period_adjustments','scenario_id'),
        ('availability','scenario_availability_adjustments','adjustment_id'),
        ('workload','scenario_task_adjustments','task_id'),
        ('hypothetical_tasks','scenario_hypothetical_tasks','hypothetical_task_id'),
        ('missed_blocks','scenario_missed_blocks','approved_block_id'),
    ):
        adjustments[key] = rows(f'''SELECT * FROM {table}
            WHERE scenario_id = :scenario_id ORDER BY {order} FOR UPDATE''', params)
    versions = rows('''SELECT av.*, sp.source_input_revision
        FROM approved_schedule_versions av
        JOIN schedule_proposals sp ON sp.proposal_id = av.approved_proposal_id
        WHERE av.period_id = :period_id AND av.superseded_at_utc IS NULL
        FOR UPDATE''', params)
    if len(versions) > 1:
        raise ValueError('Multiple active calendar versions.')
    version = versions[0] if versions else None
    blocks = []
    if version:
        vp = {'version_id': version['version_id']}
        blocks = rows('''SELECT * FROM approved_schedule_blocks
            WHERE version_id = :version_id ORDER BY start_at_utc, approved_block_id
            FOR UPDATE''', vp)
        locks = rows('''SELECT le.* FROM schedule_block_lock_events le
            JOIN approved_schedule_blocks ab ON ab.approved_block_id = le.approved_block_id
            WHERE ab.version_id = :version_id
            ORDER BY le.event_at_utc, le.lock_event_id FOR UPDATE''', vp)
        latest = {r['approved_block_id']: r for r in locks}
        sessions = rows('''SELECT ws.session_id, ws.approved_block_id, ws.session_state
            FROM work_sessions ws JOIN approved_schedule_blocks ab
            ON ab.approved_block_id = ws.approved_block_id
            WHERE ab.version_id = :version_id FOR UPDATE''', vp)
        used = {r['approved_block_id'] for r in sessions}
        reviewed = load_reviewed_block_ids(execute, version['version_id'], now, lock=True)
        for block in blocks:
            bid = block['approved_block_id']
            block['is_locked'] = latest.get(bid, {}).get('event_kind') == 'LOCK'
            block['has_activity'] = bid in used
            block['activity_reviewed'] = bid in reviewed
    capacity = rows('''SELECT * FROM capacity_segments WHERE period_id = :period_id
        ORDER BY start_at_utc, capacity_segment_id FOR UPDATE''', params)
    pending = rows('''SELECT ws.session_id FROM work_sessions ws
        JOIN executable_tasks et ON et.task_id = ws.task_id
        JOIN main_tasks mt ON mt.main_task_id = et.main_task_id
        WHERE mt.user_id = :user_id AND ws.session_state IN
        ('STARTED','PAUSED','REVIEW_REQUIRED') FOR UPDATE''', params)
    return ScenarioSnapshot(user_id, scenario_id, period['period_id'], now,
        freeze(dict(period)), freeze(dict(scenario)), freeze(preferences[0]),
        freeze(parents), freeze(units), tuple(edges), freeze(availability),
        freeze(adjustments), freeze(version), freeze(blocks), freeze(capacity), len(pending))


def capture_scenario_snapshot(user_id, scenario_id):
    """Standalone read transaction. Do not call with uncommitted writes.

    For a larger transaction, use load_locked_snapshot instead.
    Rollback on both paths releases locks without persisting any changes.
    """
    try:
        return load_locked_snapshot(user_id, scenario_id)
    finally:
        db.session.rollback()
