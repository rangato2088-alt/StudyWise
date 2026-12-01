
from dataclasses import dataclass
from datetime import datetime

from app.algorithms.max_heap import MaxHeap

from app.algorithms.locked_scheduling_engine import (
    LockedSchedulingEngine
)

from app.algorithms.schedule_validator import (
    ScheduleValidator
)


@dataclass(frozen=True)
class RepairResult:

    schedule: object
    selected_strategy: str
    attempts: tuple
    improved: bool


class AlternativeSchedulingEngine(
    LockedSchedulingEngine
):

    def __init__(
        self,
        foundation,
        capacity_provider,
        locked_blocks=(),
        strategy="DYNAMIC_PRIORITY"
    ):

        super().__init__(
            foundation,
            capacity_provider,
            locked_blocks
        )

        if strategy not in (
            "DYNAMIC_PRIORITY",
            "EARLIEST_DEADLINE",
            "SHORTEST_WORKLOAD"
        ):

            raise ValueError(
                "Invalid scheduling strategy."
            )

        self.strategy = strategy


    # ========================================
    # ALTERNATIVE TASK ORDERING
    # ========================================

    def build_ready_heap(self, completed, remaining):

        if self.strategy == "DYNAMIC_PRIORITY":

            return super().build_ready_heap(
                completed,
                remaining
            )

        ready_ids = [

            task_id

            for task_id
            in self.graph.get_ready_tasks(completed)

            if remaining.get(task_id, 0) > 0

        ]

        if self.strategy == "EARLIEST_DEADLINE":

            ranked_ids = sorted(

                ready_ids,

                key=self.tie_break_key

            )

        else:

            ranked_ids = sorted(

                ready_ids,

                key=lambda task_id: (

                    remaining[task_id],

                    self.tie_break_key(task_id)

                )

            )

        self._rank_to_task = {}

        entries = []

        for rank, task_id in enumerate(
            ranked_ids,
            start=1
        ):

            self._rank_to_task[rank] = task_id

            entries.append(
                (rank, 100)
            )

        return MaxHeap(entries)


class ScheduleRepair:

    STRATEGIES = (

        "DYNAMIC_PRIORITY",

        "EARLIEST_DEADLINE",

        "SHORTEST_WORKLOAD"

    )


    def __init__(
        self,
        foundation,
        capacity_provider,
        locked_blocks=(),
        max_attempts=3
    ):

        if (
            type(max_attempts) is not int
            or not 1 <= max_attempts <= 3
        ):

            raise ValueError(
                "Repair attempts must be between 1 and 3."
            )

        self.foundation = foundation

        self.provider = capacity_provider

        self.locked_blocks = tuple(
            locked_blocks
        )

        self.max_attempts = max_attempts


    # ========================================
    # EVALUATE SCHEDULE QUALITY
    # ========================================

    def quality(self, result):

        units = self.foundation["units"]

        parents = self.foundation["parents"]

        unfinished_deadline_tasks = 0

        deadline_shortfall = 0

        weighted_shortfall = 0

        for task_id, remaining in (
            result.remaining_minutes.items()
        ):

            if remaining <= 0:

                continue

            unit = units[task_id]

            parent = parents[
                unit.main_task_id
            ]

            if parent.deadline_at_utc is not None:

                unfinished_deadline_tasks += 1

                deadline_shortfall += remaining

            weighted_shortfall += (

                remaining * parent.importance

            )

        return (

            unfinished_deadline_tasks,

            deadline_shortfall,

            weighted_shortfall,

            result.total_unscheduled_minutes,

            -len(result.planned_completed_ids),

            result.total_break_minutes

        )


    # ========================================
    # GENERATE ALTERNATIVE SCHEDULE
    # ========================================

    def generate_candidate(self, strategy):

        engine = AlternativeSchedulingEngine(

            foundation=self.foundation,

            capacity_provider=self.provider,

            locked_blocks=self.locked_blocks,

            strategy=strategy

        )

        result = engine.generate()

        ScheduleValidator.validate(

            result,

            self.foundation,

            self.provider

        )

        return result


    # ========================================
    # BOUNDED REPAIR SEARCH
    # ========================================

    def repair(self):

        attempts = []

        best_schedule = None

        best_strategy = None

        best_quality = None

        baseline_quality = None

        for strategy in self.STRATEGIES[
            :self.max_attempts
        ]:

            try:

                result = self.generate_candidate(
                    strategy
                )

            except ValueError as error:

                attempts.append({

                    "strategy": strategy,

                    "valid": False,

                    "reason": str(error)

                })

                continue

            quality = self.quality(result)

            if strategy == "DYNAMIC_PRIORITY":

                baseline_quality = quality

            attempts.append({

                "strategy": strategy,

                "valid": True,

                "scheduled_focus_minutes":
                    result.total_focus_minutes,

                "unscheduled_minutes":
                    result.total_unscheduled_minutes,

                "completed_tasks":
                    len(result.planned_completed_ids),

                "quality": quality

            })

            if (
                best_quality is None
                or quality < best_quality
            ):

                best_quality = quality

                best_schedule = result

                best_strategy = strategy

        if best_schedule is None:

            raise ValueError(

                "No valid arrangement was found "
                "by the current bounded search."

            )

        improved = (

            baseline_quality is None

            or best_quality < baseline_quality

        )

        return RepairResult(

            schedule=best_schedule,

            selected_strategy=best_strategy,

            attempts=tuple(attempts),

            improved=improved

        )
