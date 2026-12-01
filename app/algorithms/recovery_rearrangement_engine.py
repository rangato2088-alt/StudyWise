
from dataclasses import dataclass

from app.algorithms.ordinary_recovery_engine import (
    OrdinaryRecoveryEngine
)

from app.algorithms.reserve_recovery_engine import (
    ReserveRecoveryEngine
)

from app.algorithms.schedule_change_detector import (
    ScheduleChangeDetector
)

from app.algorithms.reserve_capacity_ledger import (
    ReserveCapacityLedger
)


@dataclass(frozen=True)
class RearrangementResult:

    recovery: object

    changes: tuple

    improved: bool

    selected_strategy: str

    previous_unallocated_minutes: int

    final_unallocated_minutes: int

    recovered_minutes: int

    attempts: tuple


class RecoveryRearrangementEngine:

    STRATEGIES = (

        "DYNAMIC_PRIORITY",

        "EARLIEST_DEADLINE",

        "SHORTEST_WORKLOAD"

    )

    def __init__(
        self,
        foundation,
        capacity_provider,
        baseline,
        original_future_blocks=(),
        locked_blocks=(),
        reserve_windows=(),
        historical_blocks=()
    ):

        self.foundation = foundation

        self.provider = capacity_provider

        self.baseline = baseline

        self.original_future_blocks = tuple(
            original_future_blocks
        )

        self.locked_blocks = tuple(
            locked_blocks
        )

        self.reserve_windows = tuple(
            reserve_windows
        )

        self.historical_blocks = tuple(
            historical_blocks
        )

    def validate_inputs(self):

        ledger = ReserveCapacityLedger(
            self.reserve_windows
        )

        for block in self.original_future_blocks:

            if block.start < self.provider.now:

                raise ValueError(
                    "Historical blocks cannot be rearranged."
                )

        for block in self.locked_blocks:

            if block not in self.original_future_blocks:

                raise ValueError(
                    "Student lock missing from "
                    "the original schedule."
                )

            if block not in self.baseline.schedule.blocks:

                raise ValueError(
                    "Baseline does not preserve "
                    "a student lock."
                )

            if ledger.classify(block) == "RESERVE":

                raise ValueError(
                    "Locked reserve blocks require "
                    "reconciliation before rearrangement."
                )

    def get_changes(self, result):

        return tuple(

            ScheduleChangeDetector.compare(

                self.original_future_blocks,

                result.schedule.blocks,

                self.locked_blocks

            )

        )

    def quality(self, result):

        remaining = (
            result.schedule.remaining_minutes
        )

        changes = ScheduleChangeDetector.summarize(

            self.get_changes(result)

        )

        unfinished_tasks = sum(

            minutes > 0

            for minutes in remaining.values()

        )

        disruptions = (

            changes["MOVE"]

            + changes["REMOVE"]

        )

        # Smaller values represent better quality.

        return (

            sum(remaining.values()),

            unfinished_tasks,

            result.reserve_consumed_minutes,

            disruptions,

            changes["ADD"],

            result.schedule.total_break_minutes

        )

    def protects_existing_workload(
        self,
        candidate
    ):

        baseline_remaining = (
            self.baseline.schedule.remaining_minutes
        )

        candidate_remaining = (
            candidate.schedule.remaining_minutes
        )

        if set(baseline_remaining) != set(
            candidate_remaining
        ):

            return False

        # Prevent improvement of one task from
        # silently worsening another task.

        return all(

            candidate_remaining[task_id]
            <= previous_minutes

            for task_id, previous_minutes
            in baseline_remaining.items()

        )

    def generate_candidate(self, strategy):

        # Release temporary algorithm protections.
        # Actual student locks remain protected.

        ordinary = OrdinaryRecoveryEngine(

            foundation=self.foundation,

            capacity_provider=self.provider,

            retained_blocks=self.locked_blocks,

            locked_blocks=self.locked_blocks,

            reserve_windows=self.reserve_windows,

            strategy=strategy

        ).generate()

        candidate = ReserveRecoveryEngine(

            foundation=self.foundation,

            capacity_provider=self.provider,

            ordinary_result=ordinary,

            reserve_windows=self.reserve_windows,

            historical_blocks=self.historical_blocks,

            strategy=strategy

        ).generate()

        return candidate

    def generate(self):

        self.validate_inputs()

        previous_remaining = sum(

            self.baseline.schedule
            .remaining_minutes.values()

        )

        best = self.baseline

        best_strategy = "BASELINE"

        best_quality = self.quality(
            self.baseline
        )

        attempts = []

        # Rearrangement is unnecessary when
        # previous recovery stages succeed.

        if previous_remaining > 0:

            for strategy in self.STRATEGIES:

                try:

                    candidate = (
                        self.generate_candidate(strategy)
                    )

                    if not self.protects_existing_workload(
                        candidate
                    ):

                        attempts.append((

                            strategy,

                            "REJECTED",

                            "Existing task allocation would worsen."

                        ))

                        continue

                    candidate_quality = self.quality(
                        candidate
                    )

                    attempts.append((

                        strategy,

                        "VALID",

                        candidate_quality

                    ))

                    if candidate_quality < best_quality:

                        best = candidate

                        best_strategy = strategy

                        best_quality = candidate_quality

                except ValueError as error:

                    attempts.append((

                        strategy,

                        "INVALID",

                        str(error)

                    ))

        final_remaining = sum(

            best.schedule.remaining_minutes.values()

        )

        return RearrangementResult(

            recovery=best,

            changes=self.get_changes(best),

            improved=best_strategy != "BASELINE",

            selected_strategy=best_strategy,

            previous_unallocated_minutes=(
                previous_remaining
            ),

            final_unallocated_minutes=(
                final_remaining
            ),

            recovered_minutes=(

                previous_remaining

                - final_remaining

            ),

            attempts=tuple(attempts)

        )
