"""Internal scenario approval staging; caller must commit or roll back.
First-calendar approval remains unsupported.
"""
import json
from app.algorithms.reserve_capacity_ledger import ReserveCapacityLedger
from app.services.schedule_persistence_service import execute, save_proposal_block, utc_now
from app.services.what_if_application_inputs_service import lock_application_inputs, stage_academic_adjustments
from app.services.what_if_capacity_application_service import build_capacity_application_plan
from app.services.what_if_capacity_persistence_service import stage_capacity_changes
from app.services.what_if_engine_service import simulate_snapshot
from app.services.what_if_availability_application_service import stage_availability_changes
from app.services.what_if_persistence_service import encode
from app.services.recovery_snapshot_service import get_recovery_snapshot
from app.services.recovery_approval_service import (create_recovered_version, copy_recovery_blocks,
    transfer_student_locks, validate_locked_sessions)
from app.services.capacity_accounting_service import record_approved_capacity_reservations


def stage_scenario_approval(user_id, proposal_id, *, confirmed=False, availability_confirmed=False, placement_guard=None, split_plan=None):
    """Internal helper only; must be called once in a clean transaction.
    Never commits. Caller must roll back on any exception.
    """
    if confirmed is not True:
        raise ValueError('Explicit scenario approval is required.')
    snap, summary = lock_application_inputs(user_id, proposal_id)
    if snap.active_version is None:
        raise ValueError('First calendar application is not supported yet.')
    now = snap.captured_at_utc
    if placement_guard is not None and summary.get('recommendation_id') is None:
        raise ValueError('Placement guard requires a bound recommendation.')
    projected=snap
    if split_plan is not None:
        from app.services.recommendation_split_application_service import split_snapshot
        if summary.get('recommendation_id') is None or summary.get('smaller_steps')!={'ids':list(split_plan[1]),'items':list(split_plan[2])}:
            raise ValueError('Task breakdown requires a bound recommendation.')
        projected,ids=split_snapshot(snap,split_plan[1][0],split_plan[2])
        if ids!=split_plan[1]: raise ValueError('Task breakdown identifiers changed.')
    elif summary.get('smaller_steps') is not None:
        raise ValueError('Task breakdown approval requires validated inputs.')
    result = (simulate_snapshot(projected, placement_guard=placement_guard)
              if placement_guard is not None else simulate_snapshot(projected))
    if encode(result['sessions']) != summary['comparison']['simulated']['sessions']:
        raise ValueError('Projected calendar has changed; regenerate preview.')
    plan = build_capacity_application_plan(snap)
    if plan.requires_repreview:
        raise ValueError('Capacity reconciliation requires a new preview.')
    recovery = get_recovery_snapshot(user_id, snap.period_id, now=now)
    if recovery['version_id'] != snap.base_version_id:
        raise ValueError('Approved calendar has changed.')
    stage_capacity_changes(snap, plan, result['sessions'], availability_consent=availability_confirmed)
    stage_availability_changes(snap, plan, confirmed=availability_confirmed)
    mapping = stage_academic_adjustments(snap)
    if split_plan is not None:
        from app.services.recommendation_split_application_service import stage_split
        mapping.update(stage_split(snap,split_plan[1],split_plan[2]))
    if plan.allocation_changed:
        execute('UPDATE planning_periods SET allocation_percent=:percent,input_revision=input_revision+1 WHERE period_id=:period AND user_id=:uid',
                {'percent':plan.allocation_percent,'period':snap.period_id,'uid':user_id})
    revision = execute('SELECT input_revision FROM planning_periods WHERE period_id=:period FOR UPDATE',{'period':snap.period_id}).scalar_one()
    if execute('SELECT COUNT(*) FROM proposal_blocks WHERE proposal_id=:id',{'id':proposal_id}).scalar_one():
        raise ValueError('Scenario already contains real proposal blocks.')
    blocks = result['schedule'].blocks
    ledger = ReserveCapacityLedger(result['capacity']['provider'].reserve_windows)
    reserve = ledger.calculate(occupied_blocks=blocks,now=now)
    for block, kind in result['block_provenance']:
        tid = mapping.get(block.task_id,block.task_id)
        if tid is not None and not 0<tid<2**64:
            raise ValueError('Unmapped hypothetical task.')
        save_proposal_block(proposal_id,tid,block.kind,kind,block.start,block.end)
    for interval in reserve.free_intervals:
        save_proposal_block(proposal_id,None,'RESERVE','RESERVE',interval.start,interval.end)
    records = execute('SELECT * FROM proposal_blocks WHERE proposal_id=:id ORDER BY start_at_utc,proposal_block_id FOR UPDATE',{'id':proposal_id}).mappings().all()
    previous_end = None
    for row in records:
        if row['start_at_utc']<=utc_now() or row['end_at_utc']<=row['start_at_utc'] or (previous_end is not None and row['start_at_utc']<previous_end):
            raise ValueError('Invalid or elapsed final calendar placement.')
        previous_end = row['end_at_utc']
    validate_locked_sessions(recovery,records)
    version = create_recovered_version(snap.period_id,proposal_id,snap.active_version,now,
        change_summary='What-if scenario approved.')
    new_records = copy_recovery_blocks(proposal_id,version,len(records))
    transfer_student_locks(recovery,new_records,now)
    record_approved_capacity_reservations(user_id,snap.period_id,version)
    # Preserve the original comparison; append the real identifier mapping.
    summary['applied_task_mapping'] = {str(k):v for k,v in mapping.items()}
    summary['applied_version_id'] = version
    payload = json.dumps(summary,ensure_ascii=True,separators=(',',':'))
    if len(payload.encode('utf-8'))>65535:
        raise ValueError('Applied scenario summary is too large.')
    execute("UPDATE schedule_proposals SET proposal_status='APPROVED',source_input_revision=:revision,summary=:summary,decided_at_utc=:now WHERE proposal_id=:id",
            {'revision':revision,'summary':payload,'now':now,'id':proposal_id})
    execute("UPDATE what_if_scenarios SET scenario_status='APPLIED',updated_at_utc=:now WHERE scenario_id=:id",
            {'now':now,'id':snap.scenario_id})
    execute("UPDATE schedule_proposals SET proposal_status='STALE',decided_at_utc=:now WHERE period_id=:period AND proposal_id<>:id AND proposal_status IN ('DRAFT','READY')",
            {'now':now,'period':snap.period_id,'id':proposal_id})
    return version
