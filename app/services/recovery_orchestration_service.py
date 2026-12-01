from app.services.recovery_deadline_risk_service import (
    evaluate_recovery_deadline_risks
)


from copy import copy

from app.models.user_preference import UserPreference

from app.services.schedule_persistence_service import (
    utc_now
)

from app.services.recovery_snapshot_service import (
    get_recovery_snapshot
)

from app.services.capacity_accounting_service import (
    get_original_capacity
)

from app.services.availability_occurrence_service import (
    get_availability_occurrences
)

from app.services.focus_capacity_service import (
    build_focus_capacity_provider
)

from app.services.planning_period_service import (
    get_planning_period
)

from app.services.scheduling_foundation_service import (
    build_scheduling_foundation
)

from app.algorithms.recovery_free_capacity import (
    RecoveryInterval,
    RecoveryFreeCapacity
)

from app.algorithms.recovery_capacity_reconciler import (
    RecoveryCapacityReconciler
)

from app.algorithms.retained_session_reconciler import (
    RetainedSessionReconciler
)

from app.algorithms.repeated_recovery_engine import (
    RepeatedRecoveryEngine
)

from app.algorithms.schedule_change_detector import (
    ScheduleChangeDetector
)


STRATEGIES = (
    "DYNAMIC_PRIORITY",
    "EARLIEST_DEADLINE",
    "SHORTEST_WORKLOAD"
)


# ========================================
# VALIDATE RECOVERY REQUIREMENTS
# ========================================

def validate_recovery_snapshot(snapshot):

    if not snapshot["triggers"]["needs_recovery"]:

        raise ValueError(
            "Schedule recovery is not required."
        )

    blockers = [

        blocker

        for blocker in snapshot["blockers"]

        if blocker != "EXISTING_RESERVE_RECONCILIATION"

    ]

    if blockers:

        raise ValueError(
            "Recovery blocked: "
            + ", ".join(blockers)
        )

    if not snapshot["triggers"]["can_generate_recovery"]:

        raise ValueError(
            "Unresolved study activity prevents recovery."
        )


# ========================================
# BUILD RECONCILED CAPACITY
# ========================================

def build_recovery_provider(
    user_id,
    period_id,
    now
):

    period = get_planning_period(
        user_id,
        period_id
    )

    if period is None:

        raise ValueError(
            "Planning period not found."
        )

    preference = UserPreference.query.filter_by(
        user_id=user_id
    ).one_or_none()

    if preference is None:

        raise ValueError(
            "Study preferences are unavailable."
        )

    original = get_original_capacity(

        user_id,
        period_id

    )

    if not (

        original["normal_windows"]

        or original["reserve_windows"]

    ):

        raise ValueError(
            "Original capacity is unavailable. "
            "Legacy schedule reconciliation is required."
        )

    occurrences = get_availability_occurrences(

        user_id,
        period_id

    )

    provider = build_focus_capacity_provider(

        occurrences=occurrences,

        allocation_percent=period.allocation_percent,

        study_style=preference.study_style,

        temporary_trial=bool(
            preference.temporary_25_5_trial
        ),

        now=now

    )

    current = [

        RecoveryInterval(

            occurrence.start_at_utc,

            occurrence.end_at_utc

        )

        for occurrence in occurrences

    ]

    reconciled = RecoveryCapacityReconciler.reconcile(

        original_normal=original["normal_windows"],

        original_reserve=original["reserve_windows"],

        current_availability=current,

        now=now,

        allocation_percent=period.allocation_percent

    )

    provider = RecoveryCapacityReconciler.build_provider(

        provider,

        reconciled

    )

    return provider, reconciled


# ========================================
# COMPARE RECOVERY QUALITY
# ========================================

def recovery_quality(
    candidate,
    original_blocks,
    locked_blocks
):

    changes = ScheduleChangeDetector.compare(

        original_blocks,

        candidate.schedule.blocks,

        locked_blocks

    )

    counts = ScheduleChangeDetector.summarize(
        changes
    )

    return (

        candidate.unallocated_focus_minutes,

        sum(

            minutes > 0

            for minutes in (
                candidate.schedule.remaining_minutes.values()
            )

        ),

        candidate.retained_reserve_minutes
        + candidate.additional_reserve_minutes,

        counts["MOVE"] + counts["REMOVE"],

        counts["ADD"],

        candidate.schedule.total_break_minutes

    )


def protects_task_allocations(
    baseline,
    candidate
):

    before = baseline.schedule.remaining_minutes

    after = candidate.schedule.remaining_minutes

    if set(before) != set(after):

        return False

    return all(

        after[task_id] <= minutes

        for task_id, minutes in before.items()

    )


# ========================================
# PROTECT LOCKED TASK GROUPS
# ========================================

def get_protected_items(
    foundation,
    retained_items
):

    graph = foundation["graph"]

    protected_tasks = {

        item["block"].task_id

        for item in retained_items

        if item["is_locked"]
        and item["block"].kind == "STUDY"

    }

    # Protect prerequisites of locked tasks.

    pending = list(protected_tasks)

    while pending:

        task_id = pending.pop()

        for prerequisite in graph.get_prerequisites(
            task_id
        ):

            if prerequisite not in protected_tasks:

                protected_tasks.add(prerequisite)

                pending.append(prerequisite)

    # Preserve complete task groups and retain
    # break candidates for further reconciliation.

    return [

        item

        for item in retained_items

        if item["is_locked"]

        or item["block"].kind == "BREAK"

        or item["block"].task_id in protected_tasks

    ]


# ========================================
# GENERATE READ-ONLY RECOVERY PREVIEW
# ========================================

def generate_recovery_preview(
    user_id,
    period_id,
    now=None,
    restore_version_id=None
):

    if now is None:

        now = utc_now()

    snapshot = get_recovery_snapshot(

        user_id,

        period_id,

        now=now

    )

    if restore_version_id is None:
        validate_recovery_snapshot(snapshot)
    else:
        from app.services.schedule_restore_service import validate_restore_snapshot
        validate_restore_snapshot(snapshot)

    provider, capacity = build_recovery_provider(

        user_id,

        period_id,

        now

    )

    foundation = build_scheduling_foundation(

        user_id=user_id,

        period_id=period_id,

        focus_capacity_provider=provider,

        now=now

    )

    if foundation["input_revision"] != (
        snapshot["input_revision"]
    ):

        raise ValueError(
            "Academic inputs changed during recovery."
        )

    # Include existing normal and reserve bookings.
    # Historical blocks remain in their old version.

    existing_items = snapshot["future"]

    original_blocks = tuple(

        item["block"]

        for item in existing_items

    )

    locked_blocks = tuple(

        item["block"]

        for item in existing_items

        if item["is_locked"]

    )

    reconciliation = RetainedSessionReconciler(

        foundation,

        provider

    ).reconcile(existing_items)

    if not reconciliation.can_continue:

        raise ValueError(
            "Protected sessions conflict with "
            "current academic constraints."
        )

    # ========================================
    # STAGES 1 AND 2
    # ORDINARY AND RESERVE RECOVERY
    # ========================================

    baseline = RepeatedRecoveryEngine(

        foundation=foundation,

        capacity_provider=provider,

        retained_items=reconciliation.retained

    ).generate()

    best = baseline

    selected_strategy = "PRESERVE_EXISTING"

    best_quality = recovery_quality(

        baseline,

        original_blocks,

        locked_blocks

    )

    attempts = []

    # ========================================
    # STAGE 3
    # INTELLIGENT FUTURE REARRANGEMENT
    # ========================================

    if baseline.unallocated_focus_minutes > 0:

        protected_items = get_protected_items(

            foundation,

            reconciliation.retained

        )

        protected = RetainedSessionReconciler(

            foundation,

            provider

        ).reconcile(protected_items)

        if protected.can_continue:

            for strategy in STRATEGIES:

                try:

                    candidate = RepeatedRecoveryEngine(

                        foundation=foundation,

                        capacity_provider=provider,

                        retained_items=protected.retained,

                        strategy=strategy

                    ).generate()

                    if not protects_task_allocations(

                        baseline,

                        candidate

                    ):

                        attempts.append((

                            strategy,

                            "REJECTED",

                            "Existing task allocation would worsen."

                        ))

                        continue

                    quality = recovery_quality(

                        candidate,

                        original_blocks,

                        locked_blocks

                    )

                    attempts.append((

                        strategy,

                        "VALID",

                        quality

                    ))

                    if quality < best_quality:

                        best = candidate

                        best_quality = quality

                        selected_strategy = strategy

                except ValueError as error:

                    attempts.append((

                        strategy,

                        "INVALID",

                        str(error)

                    ))

    # ========================================
    # FINAL PROTECTION CHECKS
    # ========================================

    restore_evidence = {}
    if restore_version_id is not None:
        from app.services.schedule_restore_service import choose_restore_candidate
        best, restore_evidence = choose_restore_candidate(
            user_id, period_id, restore_version_id, now,
            snapshot, foundation, provider, best
        )
        selected_strategy = restore_evidence["restore_strategy"]

    for block in locked_blocks:

        if block not in best.schedule.blocks:

            raise ValueError(
                "Recovery would remove a student lock."
            )

    changes = ScheduleChangeDetector.compare(

        original_blocks,

        best.schedule.blocks,

        locked_blocks

    )

    future_snapshot = get_recovery_snapshot(

        user_id,

        period_id,

        now=now

    )

    if (

        future_snapshot["version_id"]
        != snapshot["version_id"]

        or future_snapshot["input_revision"]
        != snapshot["input_revision"]

        or future_snapshot["future"]
        != snapshot["future"]

    ):

        raise ValueError(
            "Calendar changed during recovery. "
            "Generate a fresh preview."
        )

    # ========================================
    # RETURN RECOVERY PREVIEW
    # ========================================

    risk_result = evaluate_recovery_deadline_risks(
        foundation=foundation,
        provider=provider,
        schedule=best.schedule,
        locked_blocks=locked_blocks
    )

    return {
        "deadline_risks": risk_result["deadline_risks"],
        "risk_counts": risk_result["risk_counts"],


        "user_id": user_id,

        "period_id": period_id,

        "base_version_id": snapshot["version_id"],

        "input_revision": snapshot["input_revision"],

        "generated_at_utc": now,

        "proposal_reason": "RESTORE" if restore_version_id is not None else "RECOVERY",
        **restore_evidence,

        "proposal_status": "PREVIEW",

        "selected_strategy": selected_strategy,

        "repair_attempts": tuple(attempts),

        "repair_improved": (
            selected_strategy != "PRESERVE_EXISTING"
        ),

        "schedule": best.schedule,

        "block_provenance": best.block_provenance,

        "changes": tuple(changes),

        "change_counts": (
            ScheduleChangeDetector.summarize(changes)
        ),

        "retained_sessions": reconciliation.retained,

        "released_sessions": reconciliation.released,

        "scheduled_focus_minutes": (
            best.schedule.total_focus_minutes
        ),

        "scheduled_break_minutes": (
            best.schedule.total_break_minutes
        ),

        "unscheduled_focus_minutes": (
            best.unallocated_focus_minutes
        ),

        "reserve_consumed_minutes": (

            best.retained_reserve_minutes

            + best.additional_reserve_minutes

        ),

        "additional_reserve_minutes": (
            best.additional_reserve_minutes
        ),

        "remaining_reserve_minutes": (
            best.remaining_reserve_minutes
        ),

        "capacity": capacity,

        "new_availability_minutes": (
            capacity.new_availability_minutes
        ),

        "removed_availability_minutes": (
            capacity.removed_availability_minutes
        ),

        "historical_blocks": snapshot["historical"],

        "locked_blocks": locked_blocks

    }
