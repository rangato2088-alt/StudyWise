
from dataclasses import dataclass
from copy import copy
from datetime import timedelta

from app.algorithms.continuous_locked_scheduling_engine import (
    ContinuousLockedSchedulingEngine
)

from app.algorithms.continuous_schedule_validator import (
    ContinuousScheduleValidator
)

from app.algorithms.reserve_capacity_ledger import (
    ReserveCapacityLedger
)

from app.algorithms.recovery_free_capacity import (
    RecoveryInterval,
    RecoveryFreeCapacity
)

from app.algorithms.schedule_change_detector import (
    ScheduleChangeDetector
)

from app.services.focus_capacity_service import (
    CapacityWindow
)


@dataclass(frozen=True)
class ReserveRecoveryResult:

    schedule: object

    changes: tuple

    block_provenance: tuple

    reserve_focus_minutes: int

    reserve_break_minutes: int

    reserve_consumed_minutes: int

    remaining_reserve_minutes: int

    unallocated_focus_minutes: int

    requires_rearrangement: bool


class ReserveRecoveryEngine:

    def __init__(
        self,
        foundation,
        capacity_provider,
        ordinary_result,
        reserve_windows,
        historical_blocks=(),
        strategy="DYNAMIC_PRIORITY"
    ):

        self.foundation = foundation

        self.provider = capacity_provider

        self.ordinary_result = ordinary_result

        self.ledger = ReserveCapacityLedger(
            reserve_windows
        )

        self.historical_blocks = tuple(
            historical_blocks
        )

        self.strategy = strategy

    def get_protected_blocks(self):

        blocks = tuple(
            self.ordinary_result.schedule.blocks
        )

        for block in blocks:

            if self.ledger.classify(block) != "NORMAL":

                raise ValueError(
                    "Ordinary recovery cannot contain "
                    "reserve allocations."
                )

        return blocks

    def validate_history(self):

        for block in self.historical_blocks:

            if block.kind not in ("STUDY", "BREAK"):

                raise ValueError(
                    "Invalid historical block kind."
                )

            if block.end > self.provider.now:

                raise ValueError(
                    "Existing future reserve allocations "
                    "require reconciliation before recovery."
                )

    def get_available_reserve(self):

        return self.ledger.calculate(

            occupied_blocks=self.historical_blocks,

            now=self.provider.now

        )

    def get_working_provider(
        self,
        protected,
        reserve_status
    ):

        # Preserve ordinary availability limits.
        # Never merge normal and reserve intervals.

        normal = (
            RecoveryFreeCapacity.find_free_intervals(

                normal_windows=(
                    self.provider.normal_windows
                ),

                occupied_blocks=(),

                reserve_windows=(
                    self.ledger.reserve_windows
                ),

                now=self.provider.now

            )
        )

        # Protect rest time around existing
        # ordinary study sessions.

        rest = timedelta(
            minutes=self.provider.pattern.break_minutes
        )

        rest_protection = [

            RecoveryInterval(

                block.start - rest,

                block.end + rest

            )

            for block in protected

            if block.kind == "STUDY"

        ]

        reserve = RecoveryFreeCapacity.subtract(

            reserve_status.free_intervals,

            rest_protection

        )

        provider = copy(self.provider)

        provider.normal_windows = sorted(

            [

                CapacityWindow(
                    interval.start,
                    interval.end,
                    "NORMAL"
                )

                for interval in [*normal, *reserve]

            ],

            key=lambda window: window.start

        )

        provider._cache = {}

        return provider

    def validate_final_schedule(
        self,
        schedule,
        protected
    ):

        for block in protected:

            if block not in schedule.blocks:

                raise ValueError(
                    "Protected ordinary session "
                    "was not preserved."
                )

        # Verify chronological rest requirements
        # across normal/reserve boundaries.

        study_blocks = sorted(

            [

                block

                for block in schedule.blocks

                if block.kind == "STUDY"

            ],

            key=lambda block: block.start

        )

        rest = timedelta(
            minutes=self.provider.pattern.break_minutes
        )

        for first, second in zip(

            study_blocks,

            study_blocks[1:]

        ):

            if (

                self.ledger.classify(first)

                != self.ledger.classify(second)

                and second.start - first.end < rest

            ):

                raise ValueError(
                    "Required rest is missing "
                    "across a capacity boundary."
                )

    def build_result(
        self,
        schedule,
        protected
    ):

        self.validate_final_schedule(
            schedule,
            protected
        )

        changes = ScheduleChangeDetector.compare(

            protected,

            schedule.blocks,

            protected

        )

        provenance = []

        reserve_focus = 0

        reserve_breaks = 0

        for block in schedule.blocks:

            capacity_kind = self.ledger.classify(
                block
            )

            provenance.append(
                (block, capacity_kind)
            )

            if capacity_kind != "RESERVE":

                continue

            if block.kind == "STUDY":

                reserve_focus += block.minutes

            elif block.kind == "BREAK":

                reserve_breaks += block.minutes

        reserve_status = self.ledger.calculate(

            occupied_blocks=[

                *self.historical_blocks,

                *schedule.blocks

            ],

            now=self.provider.now

        )

        remaining_work = sum(

            schedule.remaining_minutes.values()

        )

        return ReserveRecoveryResult(

            schedule=schedule,

            changes=tuple(changes),

            block_provenance=tuple(provenance),

            reserve_focus_minutes=reserve_focus,

            reserve_break_minutes=reserve_breaks,

            reserve_consumed_minutes=(
                reserve_focus + reserve_breaks
            ),

            remaining_reserve_minutes=(
                reserve_status.remaining_reserve_minutes
            ),

            unallocated_focus_minutes=remaining_work,

            requires_rearrangement=(
                remaining_work > 0
            )

        )

    def generate(self):

        self.validate_history()

        protected = self.get_protected_blocks()

        ordinary_schedule = (
            self.ordinary_result.schedule
        )

        reserve_status = (
            self.get_available_reserve()
        )

        remaining_work = sum(

            ordinary_schedule.remaining_minutes.values()

        )

        # Do not consume reserve when ordinary
        # scheduling has already covered all work.

        if remaining_work == 0:

            return self.build_result(

                ordinary_schedule,

                protected

            )

        if reserve_status.remaining_reserve_minutes == 0:

            return self.build_result(

                ordinary_schedule,

                protected

            )

        working_provider = self.get_working_provider(

            protected,

            reserve_status

        )

        engine = ContinuousLockedSchedulingEngine(

            foundation=self.foundation,

            capacity_provider=working_provider,

            locked_blocks=protected,

            strategy=self.strategy

        )

        candidate = engine.generate()

        ContinuousScheduleValidator.validate(

            candidate,

            self.foundation,

            working_provider

        )

        if (

            candidate.total_focus_minutes

            < ordinary_schedule.total_focus_minutes

        ):

            raise ValueError(
                "Reserve recovery reduced "
                "existing allocated workload."
            )

        return self.build_result(

            candidate,

            protected

        )
