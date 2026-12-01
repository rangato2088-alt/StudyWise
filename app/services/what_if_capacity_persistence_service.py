"""Internal capacity staging. Caller must complete calendar approval or roll back.

Never commits. Does not modify availability rules or allocation preference.
"""
from app.services.schedule_persistence_service import execute
from app.services.what_if_capacity_application_service import (
    build_capacity_application_plan, validate_future_reservation_provenance,
    validate_planned_placements,
)
from app.services.recovery_snapshot_service import get_recovery_snapshot
from app.services.recovery_approval_service import release_future_reservations
from app.services.historical_capacity_service import settle_historical_reservations
from app.services.what_if_capacity_service import future_intervals


def stage_capacity_changes(snapshot, plan, sessions, *, availability_consent=False):
    """Call once, with locked, freshly validated application inputs, before version replacement.

    Release old future bookings before retiring segments. The caller must roll back
    on any exception and must persist actual availability, allocation and calendar
    changes in the same transaction. No public route should call this alone.
    """
    now = snapshot.captured_at_utc
    if plan != build_capacity_application_plan(snapshot):
        raise ValueError('Capacity plan differs from locked inputs.')
    if plan.requires_availability_consent and availability_consent is not True:
        raise ValueError('Explicit availability consent is required.')
    if snapshot.pending_activity_count:
        raise ValueError('Pending study activity prevents application.')
    validate_planned_placements(plan, sessions, now)
    current = execute("""SELECT * FROM capacity_segments WHERE period_id=:period
        ORDER BY start_at_utc,capacity_segment_id FOR UPDATE""",
        {'period':snapshot.period_id}).mappings().all()
    if [dict(r) for r in current] != [dict(r) for r in snapshot.capacity_segments]:
        raise ValueError('Capacity changed after snapshot.')
    validate_future_reservation_provenance(snapshot)
    released = 0
    historical = {'consumed_minutes':0,'expired_minutes':0,'created_events':0}
    if snapshot.active_version is not None:
        recovery = get_recovery_snapshot(snapshot.user_id,snapshot.period_id,now=now)
        if recovery['version_id'] != snapshot.base_version_id:
            raise ValueError('Calendar version changed.')
        blockers = set(recovery['blockers']) - {'EXISTING_RESERVE_RECONCILIATION'}
        if blockers or recovery['used_future']:
            raise ValueError('Calendar activity requires reconciliation: '+', '.join(sorted(blockers)))
        expected = {b['approved_block_id'] for b in snapshot.approved_blocks
            if b['block_kind'] in ('STUDY','BREAK') and b['start_at_utc']>now}
        if expected != {i['approved_block_id'] for i in recovery['future']}:
            raise ValueError('Future calendar changed.')
        historical = settle_historical_reservations(recovery,now)
        released = release_future_reservations(recovery,now)
    for sid in plan.retired_segment_ids:
        result = execute("""UPDATE capacity_segments SET retired_at_utc=:now
            WHERE period_id=:period AND capacity_segment_id=:id AND retired_at_utc IS NULL""",
            {'now':now,'period':snapshot.period_id,'id':sid})
        if result.rowcount != 1:
            raise ValueError('Capacity segment retirement conflict.')
    created = []
    for segment in plan.new_segments:
        result = execute("""INSERT INTO capacity_segments
            (period_id,source_availability_occurrence_id,start_at_utc,end_at_utc,initial_capacity_kind)
            VALUES (:period,NULL,:start,:end,:kind)""",
            {'period':snapshot.period_id,'start':segment.start,'end':segment.end,'kind':segment.kind})
        created.append(result.lastrowid)
    active = execute("""SELECT * FROM capacity_segments WHERE period_id=:period
        AND retired_at_utc IS NULL ORDER BY start_at_utc,capacity_segment_id FOR UPDATE""",
        {'period':snapshot.period_id}).mappings().all()
    geometry = []
    for row in active:
        for a,b in future_intervals([(row['start_at_utc'],row['end_at_utc'])],now):
            geometry.append((a,b,row['initial_capacity_kind']))
    if sorted(geometry) != sorted((s.start,s.end,s.kind) for s in plan.future_segments):
        raise ValueError('Persisted capacity differs from approved plan.')
    return {'created_segment_ids':tuple(created),'retired_segment_ids':plan.retired_segment_ids,
            'released_minutes':released,'historical':historical}
