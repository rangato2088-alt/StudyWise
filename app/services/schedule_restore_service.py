"""Historical placements are preferences, never a rollback of academic state."""
from app.services.schedule_persistence_service import execute
from app.algorithms.scheduling_engine import ScheduledBlock
from app.algorithms.retained_session_reconciler import RetainedSessionReconciler
from app.algorithms.repeated_recovery_engine import RepeatedRecoveryEngine


def validate_restore_snapshot(snapshot):
    blockers = [b for b in snapshot["blockers"]
                if b != "EXISTING_RESERVE_RECONCILIATION"]
    if blockers or snapshot["used_future"]:
        raise ValueError("Restoration blocked: " + ", ".join(
            blockers or ["USED_FUTURE_SESSION"]))
    if snapshot["triggers"]["needs_recovery"] and not snapshot["triggers"]["can_generate_recovery"]:
        raise ValueError("Unresolved study activity prevents restoration.")


def load_restore_source(user_id, period_id, version_id, now):
    version = execute("""
        SELECT av.* FROM approved_schedule_versions av
        JOIN planning_periods pp ON pp.period_id = av.period_id
        WHERE av.version_id = :version_id AND av.period_id = :period_id
          AND pp.user_id = :user_id AND av.superseded_at_utc IS NOT NULL
    """, {"version_id": version_id, "period_id": period_id,
          "user_id": user_id}).mappings().one_or_none()
    if version is None:
        raise ValueError("Previous approved version not found.")
    rows = execute("""
        SELECT ab.*, EXISTS (SELECT 1 FROM work_sessions ws
            WHERE ws.approved_block_id = ab.approved_block_id) AS has_activity
        FROM approved_schedule_blocks ab
        WHERE ab.version_id = :version_id AND ab.start_at_utc > :now
          AND ab.block_kind IN ('STUDY', 'BREAK')
        ORDER BY ab.start_at_utc, ab.approved_block_id
    """, {"version_id": version_id, "now": now}).mappings().all()
    return version, [{"approved_block_id": row["approved_block_id"],
        "block": ScheduledBlock(kind=row["block_kind"], task_id=row["task_id"],
                                start=row["start_at_utc"], end=row["end_at_utc"]),
        "capacity_kind": row["original_capacity_kind"],
        "has_activity": bool(row["has_activity"]), "is_locked": False,
        "status": None} for row in rows]


def choose_restore_candidate(user_id, period_id, version_id, now,
                             snapshot, foundation, provider, baseline):
    from app.services.recovery_orchestration_service import (
        get_protected_items, protects_task_allocations, STRATEGIES)
    version, source = load_restore_source(user_id, period_id, version_id, now)
    # Current locked task groups and prerequisites take precedence.
    current = RetainedSessionReconciler(foundation, provider).reconcile(snapshot["future"])
    protected = get_protected_items(foundation, current.retained)
    tasks = {i["block"].task_id for i in protected if i["block"].kind == "STUDY"}
    candidates = list(protected)
    for item in source:
        block = item["block"]
        if item["has_activity"] or block.task_id in tasks:
            continue
        if any(block.start < p["block"].end and p["block"].start < block.end
               for p in protected):
            continue
        candidates.append(item)
    def key(block, kind):
        return (block.kind, block.task_id, block.start, block.end, kind)
    desired = {key(i["block"], i["capacity_kind"]) for i in source if not i["has_activity"]}
    def matches(result):
        return sum(key(block, kind) in desired for block, kind in result.block_provenance)
    def quality(result):
        return (result.unallocated_focus_minutes,
                result.retained_reserve_minutes + result.additional_reserve_minutes,
                -matches(result))
    best = baseline
    strategy_name = "CURRENT_CALENDAR_FALLBACK"
    reconciled = RetainedSessionReconciler(foundation, provider).reconcile(candidates)
    if reconciled.can_continue:
        for strategy in STRATEGIES:
            try:
                candidate = RepeatedRecoveryEngine(foundation, provider,
                    retained_items=reconciled.retained, strategy=strategy).generate()
            except ValueError:
                continue
            if protects_task_allocations(baseline, candidate) and quality(candidate) < quality(best):
                best = candidate
                strategy_name = "RESTORE_" + strategy
    return best, {"restore_version_id": version_id,
                  "restore_version_number": version["version_number"],
                  "restore_strategy": strategy_name,
                  "restore_candidate_blocks": len(desired),
                  "restore_matched_blocks": matches(best)}


def generate_restore_proposal(user_id, period_id, version_id):
    if type(version_id) is not int or version_id <= 0:
        raise ValueError("Invalid restoration source version.")
    from app.services.recovery_persistence_service import generate_and_save_recovery_proposal
    return generate_and_save_recovery_proposal(user_id, period_id, restore_version_id=version_id)
