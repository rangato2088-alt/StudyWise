
from copy import copy
from dataclasses import dataclass
from datetime import timedelta

from app.algorithms.continuous_locked_scheduling_engine import (
    ContinuousLockedSchedulingEngine
)

from app.algorithms.recovery_free_capacity import (
    RecoveryFreeCapacity,
    RecoveryInterval
)

from app.algorithms.reserve_capacity_ledger import (
    ReserveCapacityLedger
)

from app.algorithms.schedule_change_detector import (
    ScheduleChangeDetector
)

from app.algorithms.retained_session_reconciler import (
    RetainedSessionReconciler
)

from app.services.focus_capacity_service import (
    CapacityWindow
)


@dataclass(frozen=True)
class RepeatedRecoveryResult:

    schedule: object

    changes: tuple

    block_provenance: tuple

    retained_reserve_minutes: int

    additional_reserve_minutes: int

    remaining_reserve_minutes: int

    unallocated_focus_minutes: int

    requires_rearrangement: bool


class RestrictedRecoveryScheduler(
    ContinuousLockedSchedulingEngine
):

    def __init__(
        self,
        foundation,
        capacity_provider,
        locked_blocks,
        allowed_windows,
        strategy="DYNAMIC_PRIORITY"
    ):

        self.allowed_windows = tuple(
            allowed_windows
        )

        super().__init__(
            foundation,
            capacity_provider,
            locked_blocks,
            strategy
        )

    def get_free_windows(self):

        gaps = super().get_free_windows()

        # Protect rest around retained sessions,
        # including across capacity boundaries.

        rest = timedelta(
            minutes=self.pattern.break_minutes
        )

        protection = [

            RecoveryInterval(
                block.start - rest,
                block.end + rest
            )

            for block in self.locked_blocks

            if block.kind == "STUDY"

        ]

        available = []

        for gap in gaps:

            for window in self.allowed_windows:

                start = max(
                    gap.start,
                    window.start
                )

                end = min(
                    gap.end,
                    window.end
                )

                if start < end:

                    available.append(
                        RecoveryInterval(start, end)
                    )

        free = RecoveryFreeCapacity.subtract(
            available,
            protection
        )

        return [

            CapacityWindow(
                interval.start,
                interval.end,
                "NORMAL"
            )

            for interval in free

        ]

    def generate(self):

        # The parent engine bypasses free-window
        # searching when there are no locked blocks.
        # Restrict its provider explicitly in that case.

        if not self.locked_blocks:

            original = self.provider

            working = copy(original)

            working.normal_windows = list(
                self.allowed_windows
            )

            working._cache = {}

            try:

                self.provider = working

                return super().generate()

            finally:

                self.provider = original

        return super().generate()


class RepeatedRecoveryEngine:

    def __init__(
        self,
        foundation,
        capacity_provider,
        retained_items=(),
        strategy="DYNAMIC_PRIORITY"
    ):

        self.foundation = foundation

        self.provider = capacity_provider

        self.retained_items = tuple(
            retained_items
        )

        self.strategy = strategy

        self.ledger = ReserveCapacityLedger(
            self.provider.reserve_windows
        )

    def get_validation_provider(self):

        provider = copy(self.provider)

        provider.normal_windows = sorted(

            [

                CapacityWindow(
                    window.start,
                    window.end,
                    "NORMAL"
                )

                for window in [

                    *self.provider.normal_windows,

                    *self.provider.reserve_windows

                ]

            ],

            key=lambda window: window.start

        )

        for first, second in zip(

            provider.normal_windows,

            provider.normal_windows[1:]

        ):

            if first.end > second.start:

                raise ValueError(
                    "Normal and reserve capacity overlap."
                )

        provider._cache = {}

        return provider

    def validate_rest(self, blocks):

        studies = [

            block for block in blocks

            if block.kind == "STUDY"

        ]

        required = timedelta(
            minutes=self.provider.pattern.break_minutes
        )

        for first, second in zip(

            studies,

            studies[1:]

        ):

            if (

                self.ledger.classify(first)
                != self.ledger.classify(second)

                and second.start - first.end < required

            ):

                raise ValueError(
                    "Required rest is missing across "
                    "a capacity boundary."
                )

    def validate_retained_items(self):

        result = RetainedSessionReconciler(

            self.foundation,

            self.provider

        ).reconcile(self.retained_items)

        if result.conflicts or result.released:

            raise ValueError(
                "Retained sessions require reconciliation."
            )

        blocks = tuple(

            item["block"]

            for item in result.retained

        )

        for item in result.retained:

            if self.ledger.classify(
                item["block"]
            ) != item["capacity_kind"]:

                raise ValueError(
                    "Capacity provenance mismatch."
                )

        self.validate_rest(blocks)

        return blocks

    def generate_stage(
        self,
        protected,
        allowed_windows
    ):

        scheduler = RestrictedRecoveryScheduler(

            foundation=self.foundation,

            capacity_provider=(
                self.get_validation_provider()
            ),

            locked_blocks=protected,

            allowed_windows=allowed_windows,

            strategy=self.strategy

        )

        return scheduler.generate()

    def generate(self):

        retained = self.validate_retained_items()

        before = self.ledger.calculate(

            occupied_blocks=retained,

            now=self.provider.now

        )

        # Stage 1:
        # Preserve existing reserve bookings,
        # but allocate new work only in ordinary time.

        ordinary = self.generate_stage(

            retained,

            self.provider.normal_windows

        )

        self.validate_rest(ordinary.blocks)

        final = ordinary

        # Stage 2:
        # Consider reserve only when ordinary
        # recovery leaves unfinished workload.

        if (

            sum(ordinary.remaining_minutes.values()) > 0

            and before.remaining_reserve_minutes > 0

        ):

            candidate = self.generate_stage(

                ordinary.blocks,

                [

                    CapacityWindow(
                        window.start,
                        window.end,
                        "RESERVE"
                    )

                    for window in before.free_intervals

                ]

            )

            self.validate_rest(candidate.blocks)

            final = candidate

        for block in retained:

            if block not in final.blocks:

                raise ValueError(
                    "An existing protected session was lost."
                )

        after = self.ledger.calculate(

            occupied_blocks=final.blocks,

            now=self.provider.now

        )

        additional = (

            after.occupied_reserve_minutes

            - before.occupied_reserve_minutes

        )

        if additional < 0:

            raise ValueError(
                "Invalid reserve accounting."
            )

        remaining = sum(
            final.remaining_minutes.values()
        )

        return RepeatedRecoveryResult(

            schedule=final,

            changes=tuple(

                ScheduleChangeDetector.compare(
                    retained,
                    final.blocks,
                    retained
                )

            ),

            block_provenance=tuple(

                (block, self.ledger.classify(block))

                for block in final.blocks

            ),

            retained_reserve_minutes=(
                before.occupied_reserve_minutes
            ),

            additional_reserve_minutes=additional,

            remaining_reserve_minutes=(
                after.remaining_reserve_minutes
            ),

            unallocated_focus_minutes=remaining,

            requires_rearrangement=remaining > 0

        )
