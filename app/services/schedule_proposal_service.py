
from datetime import datetime, timezone

from app.algorithms.continuous_schedule_repair import (
    ContinuousScheduleRepair as ScheduleRepair
)

from app.algorithms.continuous_deadline_risk_analyzer import (
    ContinuousDeadlineRiskAnalyzer as DeadlineRiskAnalyzer
)

from app.algorithms.priority_calculator import (
    PriorityCalculator
)

from app.models.user_preference import UserPreference

from app.services.planning_period_service import (
    get_planning_period
)

from app.services.availability_occurrence_service import (
    get_availability_occurrences
)

from app.services.focus_capacity_service import (
    build_focus_capacity_provider
)

from app.services.scheduling_foundation_service import (
    build_scheduling_foundation
)


def generate_schedule_proposal(
    user_id,
    period_id,
    locked_blocks=(),
    now=None,
    max_attempts=3
):

    if now is None:

        now = datetime.now(timezone.utc)

    now = PriorityCalculator.normalize_datetime(
        now
    )

    locked_blocks = tuple(locked_blocks)

    # ========================================
    # VALIDATE PLANNING PERIOD
    # ========================================

    period = get_planning_period(
        user_id,
        period_id
    )

    if period is None:

        raise ValueError(
            "Planning period not found."
        )

    if period.period_status == "CLOSED":

        raise ValueError(
            "Closed planning periods cannot be scheduled."
        )

    # ========================================
    # LOAD STUDENT PREFERENCES
    # ========================================

    preference = UserPreference.query.filter_by(

        user_id=user_id

    ).first()

    if preference is None:

        raise ValueError(
            "Complete your study preferences first."
        )

    # ========================================
    # LOAD ACTUAL AVAILABILITY
    # ========================================

    occurrences = get_availability_occurrences(

        user_id,

        period_id

    )

    # ========================================
    # BUILD FOCUS CAPACITY PROVIDER
    # ========================================

    provider = build_focus_capacity_provider(

        occurrences=occurrences,

        allocation_percent=period.allocation_percent,

        study_style=preference.study_style,

        temporary_trial=bool(
            preference.temporary_25_5_trial
        ),

        now=now

    )

    # ========================================
    # BUILD SCHEDULING FOUNDATION
    # ========================================

    foundation = build_scheduling_foundation(

        user_id=user_id,

        period_id=period_id,

        focus_capacity_provider=provider,

        now=now

    )

    # ========================================
    # GENERATE AND REPAIR SCHEDULE
    # ========================================

    repair = ScheduleRepair(

        foundation=foundation,

        capacity_provider=provider,

        locked_blocks=locked_blocks,

        max_attempts=max_attempts

    ).repair()

    schedule = repair.schedule

    # ========================================
    # ANALYZE DEADLINE RISKS
    # ========================================

    risks = DeadlineRiskAnalyzer(

        foundation=foundation,

        capacity_provider=provider,

        schedule=schedule,

        locked_blocks=locked_blocks

    ).analyze()

    # ========================================
    # BUILD STUDENT-FRIENDLY SESSION DATA
    # ========================================

    sessions = []

    for block in schedule.blocks:

        title = "Suggested break"

        if block.task_id is not None:

            unit = foundation["units"][
                block.task_id
            ]

            parent = foundation["parents"][
                unit.main_task_id
            ]

            title = parent.title

            if unit.subtask_title:

                title = (
                    f"{title} / {unit.subtask_title}"
                )

        sessions.append({

            "kind": block.kind,

            "task_id": block.task_id,

            "title": title,

            "start_at_utc": block.start,

            "end_at_utc": block.end,

            "duration_minutes": block.minutes,

            "locked": block in locked_blocks

        })

    # ========================================
    # SUMMARIZE DEADLINE RISKS
    # ========================================

    risk_counts = {

        "ON_TRACK": 0,

        "AT_RISK": 0,

        "OVERDUE": 0,

        "UNRESOLVED": 0

    }

    for risk in risks:

        risk_counts[risk.warning_level] += 1

    # ========================================
    # RETURN READ-ONLY PROPOSAL
    # ========================================

    return {

        "user_id": user_id,

        "period_id": period.period_id,

        "input_revision":
            foundation["input_revision"],

        "generated_at_utc": now,

        "timezone_name":
            preference.timezone_name,

        "proposal_status": "PREVIEW",

        "selected_strategy":
            repair.selected_strategy,

        "repair_improved": repair.improved,

        "repair_attempts": repair.attempts,

        "provisional_study_style":
            provider.pattern.provisional,

        "capacity": provider.get_summary(),

        "sessions": sessions,

        "deadline_risks": risks,

        "risk_counts": risk_counts,

        "pending_task_count": len(
            foundation["pending_task_ids"]
        ),

        "planned_completed_task_count": len(
            schedule.planned_completed_ids
        ),

        "total_remaining_focus_minutes":
            foundation["total_remaining_focus_minutes"],

        "scheduled_focus_minutes":
            schedule.total_focus_minutes,

        "scheduled_break_minutes":
            schedule.total_break_minutes,

        "unscheduled_focus_minutes":
            schedule.total_unscheduled_minutes,

        "remaining_minutes":
            schedule.remaining_minutes

    }
