
from dataclasses import dataclass
from copy import copy

from app.algorithms.continuous_locked_scheduling_engine import (
    ContinuousLockedSchedulingEngine
)

from app.algorithms.continuous_schedule_validator import (
    ContinuousScheduleValidator
)

from app.algorithms.recovery_workload import (
    RecoveryWorkload
)

from app.algorithms.recovery_free_capacity import (
    RecoveryFreeCapacity,
    RecoveryInterval
)

from app.algorithms.schedule_change_detector import (
    ScheduleChangeDetector
)

from app.services.focus_capacity_service import (
    CapacityWindow
)


@dataclass(frozen=True)
class OrdinaryRecoveryResult:

    schedule: object

    changes: tuple

    retained_focus_minutes: int

    added_focus_minutes: int

    unallocated_focus_minutes: int

    requires_rearrangement: bool

    free_capacity_minutes: int


class OrdinaryRecoveryEngine:

    def __init__(
        self,
        foundation,
        capacity_provider,
        retained_blocks=(),
        locked_blocks=(),
        reserve_windows=(),
        strategy="DYNAMIC_PRIORITY"
    ):

        self.foundation = foundation

        self.provider = capacity_provider

        self.retained_blocks = tuple(
            retained_blocks
        )

        self.locked_blocks = tuple(
            locked_blocks
        )

        self.reserve_windows = tuple(
            reserve_windows
        )

        self.strategy = strategy

    def validate_protected_blocks(self):

        for block in self.locked_blocks:

            if block not in self.retained_blocks:

                raise ValueError(
                    "A protected student lock "
                    "cannot be removed."
                )

        for block in self.retained_blocks:

            if block.kind not in ("STUDY", "BREAK"):

                raise ValueError(
                    "Invalid retained block kind."
                )

            if block.start < self.provider.now:

                raise ValueError(
                    "Elapsed blocks cannot be "
                    "included in future recovery."
                )

            if block.end <= block.start:

                raise ValueError(
                    "Invalid retained block duration."
                )

    def get_normal_provider(self):

        # Never use reserve intervals during
        # ordinary recovery.

        intervals = (
            RecoveryFreeCapacity.find_free_intervals(

                normal_windows=(
                    self.provider.normal_windows
                ),

                occupied_blocks=(),

                reserve_windows=(
                    self.reserve_windows
                ),

                now=self.provider.now

            )
        )

        working_provider = copy(
            self.provider
        )

        working_provider.normal_windows = [

            CapacityWindow(

                interval.start,

                interval.end,

                "NORMAL"

            )

            for interval in intervals

        ]

        working_provider._cache = {}

        return working_provider

    def calculate_workload(
        self,
        engine
    ):

        retained = {}

        for block in self.retained_blocks:

            if block.kind != "STUDY":

                continue

            retained[block.task_id] = (

                retained.get(
                    block.task_id, 0
                )

                + block.minutes

            )

        results = []

        for task_id in self.foundation[
            "pending_task_ids"
        ]:

            unit = engine.units[task_id]

            result = RecoveryWorkload.calculate(

                task_id=task_id,

                remaining_minutes=(
                    unit.remaining_focus_minutes
                ),

                retained_minutes=(
                    retained.get(task_id, 0)
                ),

                splitting_allowed=(
                    unit.splitting_allowed
                )

            )

            results.append(result)

        return results

    def generate(self):

        self.validate_protected_blocks()

        working_provider = (
            self.get_normal_provider()
        )

        engine = ContinuousLockedSchedulingEngine(

            foundation=self.foundation,

            capacity_provider=working_provider,

            locked_blocks=self.retained_blocks,

            strategy=self.strategy

        )

        workload = self.calculate_workload(
            engine
        )

        if any(

            item.requires_rearrangement

            for item in workload

        ):

            raise ValueError(
                "Existing retained workload requires "
                "rearrangement before recovery."
            )

        free_windows = engine.get_free_windows()

        free_capacity = (
            RecoveryFreeCapacity.total_minutes(
                [
                    RecoveryInterval(
                        window.start,
                        window.end
                    )
                    for window in free_windows
                ]
            )
        )

        schedule = engine.generate()

        ContinuousScheduleValidator.validate(

            schedule,

            self.foundation,

            working_provider

        )

        changes = ScheduleChangeDetector.compare(

            self.retained_blocks,

            schedule.blocks,

            self.locked_blocks

        )

        for change in changes:

            if change.change_kind in (
                "REMOVE",
                "MOVE"
            ):

                raise ValueError(
                    "Ordinary recovery must preserve "
                    "all retained calendar sessions."
                )

        retained_focus = sum(

            block.minutes

            for block in self.retained_blocks

            if block.kind == "STUDY"

        )

        added_focus = (

            schedule.total_focus_minutes

            - retained_focus

        )

        if added_focus < 0:

            raise ValueError(
                "Invalid recovery workload accounting."
            )

        unallocated_focus = sum(

            schedule.remaining_minutes.values()

        )

        # Additional defence against accidental
        # allocation inside reserved capacity.

        for block in schedule.blocks:

            for reserve in self.reserve_windows:

                if (

                    block.start < reserve.end

                    and reserve.start < block.end

                ):

                    raise ValueError(
                        "Ordinary recovery cannot "
                        "consume reserve capacity."
                    )

        return OrdinaryRecoveryResult(

            schedule=schedule,

            changes=tuple(changes),

            retained_focus_minutes=retained_focus,

            added_focus_minutes=added_focus,

            unallocated_focus_minutes=(
                unallocated_focus
            ),

            requires_rearrangement=(
                unallocated_focus > 0
            ),

            free_capacity_minutes=free_capacity

        )
