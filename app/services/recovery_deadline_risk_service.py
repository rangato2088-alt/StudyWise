
from copy import copy

from app.algorithms.continuous_deadline_risk_analyzer import (
    ContinuousDeadlineRiskAnalyzer
)

from app.services.focus_capacity_service import (
    CapacityWindow
)

from app.services.schedule_persistence_service import (
    execute,
    map_risk_reason,
    map_unplaced_reason
)


def build_risk_provider(provider):

    working = copy(provider)

    # Include both ordinary and reserve capacity.
    # Preserve separate continuous window boundaries.

    working.normal_windows = sorted(

        [

            CapacityWindow(

                window.start,

                window.end,

                "NORMAL"

            )

            for window in [

                *provider.normal_windows,

                *provider.reserve_windows

            ]

        ],

        key=lambda window: window.start

    )

    working.reserve_windows = []

    working._cache = {}

    for first, second in zip(

        working.normal_windows,

        working.normal_windows[1:]

    ):

        if first.end > second.start:

            raise ValueError(
                "Overlapping recovery risk capacity."
            )

    return working


def evaluate_recovery_deadline_risks(
    foundation,
    provider,
    schedule,
    locked_blocks=()
):

    risk_provider = build_risk_provider(
        provider
    )

    risks = ContinuousDeadlineRiskAnalyzer(

        foundation=foundation,

        capacity_provider=risk_provider,

        schedule=schedule,

        locked_blocks=locked_blocks

    ).analyze()

    counts = {

        "ON_TRACK": 0,

        "AT_RISK": 0,

        "OVERDUE": 0,

        "UNRESOLVED": 0

    }

    evidence = []

    for risk in risks:

        counts[risk.warning_level] += 1

        state = risk.warning_level

        if state == "UNRESOLVED":

            state = "UNRESOLVED_SEARCH"

        evidence.append({

            "task_id": risk.task_id,

            "deadline_at_utc": (

                risk.deadline.isoformat()

                if risk.deadline is not None

                else None

            ),

            "risk_state": state,

            "required_minutes": (
                risk.required_minutes
            ),

            "usable_minutes_before_deadline": (
                risk_provider(risk.deadline)
            ),

            "unallocated_minutes": (
                schedule.remaining_minutes[
                    risk.task_id
                ]
            ),

            "reason_code": map_risk_reason(
                risk
            ),

            "unplaced_reason_code": (
                map_unplaced_reason(risk)
            ),

            "reason": risk.reason,

            "recommended_action": (
                risk.recommended_action
            )

        })

    return {

        "risk_counts": counts,

        "deadline_risks": evidence

    }


def save_recovery_risk_evaluations(
    period_id,
    preview,
    now
):

    for risk in preview["deadline_risks"]:

        explanation = (

            risk["reason"]

            + " "

            + risk["recommended_action"]

        )[:800]

        execute("""
            INSERT INTO deadline_risk_evaluations (
                period_id,
                task_id,
                evaluated_at_utc,
                remaining_minutes,
                usable_minutes_before_deadline,
                risk_state,
                reason_code,
                explanation
            )
            VALUES (
                :period_id,
                :task_id,
                :evaluated_at,
                :remaining,
                :usable,
                :risk_state,
                :reason_code,
                :explanation
            )
        """, {

            "period_id": period_id,

            "task_id": risk["task_id"],

            "evaluated_at": now,

            "remaining": risk["required_minutes"],

            "usable": risk[
                "usable_minutes_before_deadline"
            ],

            "risk_state": risk["risk_state"],

            "reason_code": risk["reason_code"],

            "explanation": explanation

        })

    # The calling persistence service owns
    # the transaction. Do not commit here.
