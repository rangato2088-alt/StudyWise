
from dataclasses import dataclass
from copy import copy
from datetime import timedelta

from app.algorithms.recovery_free_capacity import (
    RecoveryInterval,
    RecoveryFreeCapacity
)

from app.services.focus_capacity_service import (
    CapacityWindow
)


@dataclass(frozen=True)
class ReconciledCapacity:

    normal_windows: tuple

    reserve_windows: tuple

    new_availability: tuple

    removed_availability: tuple

    normal_minutes: int

    reserve_minutes: int

    new_availability_minutes: int

    removed_availability_minutes: int


class RecoveryCapacityReconciler:

    @staticmethod
    def normalize(intervals):

        result = []

        for item in intervals:

            start = (
                RecoveryFreeCapacity.ceil_minute(
                    item.start
                )
            )

            end = (
                RecoveryFreeCapacity.floor_minute(
                    item.end
                )
            )

            if end > start:

                result.append(
                    RecoveryInterval(start, end)
                )

        return RecoveryFreeCapacity.merge(
            result
        )

    @classmethod
    def intersect(cls, first, second):

        first = cls.normalize(first)

        second = cls.normalize(second)

        result = []

        i = 0

        j = 0

        while i < len(first) and j < len(second):

            start = max(
                first[i].start,
                second[j].start
            )

            end = min(
                first[i].end,
                second[j].end
            )

            if start < end:

                result.append(
                    RecoveryInterval(start, end)
                )

            if first[i].end <= second[j].end:

                i += 1

            else:

                j += 1

        return result

    @classmethod
    def reconcile(
        cls,
        original_normal,
        original_reserve,
        current_availability,
        now,
        allocation_percent=None
    ):

        normal = cls.normalize(
            original_normal
        )

        reserve = cls.normalize(
            original_reserve
        )

        current = cls.normalize(
            current_availability
        )

        if cls.intersect(normal, reserve):

            raise ValueError(
                "Original normal and reserve "
                "capacity overlap."
            )

        current = (
            RecoveryFreeCapacity.find_free_intervals(

                normal_windows=current,

                occupied_blocks=(),

                reserve_windows=(),

                now=now

            )
        )

        original = RecoveryFreeCapacity.merge(

            normal + reserve

        )

        original_future = (
            RecoveryFreeCapacity.find_free_intervals(

                normal_windows=original,

                occupied_blocks=(),

                reserve_windows=(),

                now=now

            )
        )

        retained_normal = cls.intersect(

            normal,

            current

        )

        retained_reserve = cls.intersect(

            reserve,

            current

        )

        new_availability = (
            RecoveryFreeCapacity.subtract(

                current,

                original

            )
        )

        removed_availability = (
            RecoveryFreeCapacity.subtract(

                original_future,

                current

            )
        )

        # Existing segment boundaries remain intact for ledger provenance.
        # Allocate only newly available minutes, not the previously classified time.
        if allocation_percent is not None:
            if type(allocation_percent) is not int or allocation_percent not in (70, 80, 90, 100):
                raise ValueError("Invalid allocation percentage.")
            retained_normal = [piece for window in original_normal
                               for piece in cls.intersect([window], current)]
            retained_reserve = [piece for window in original_reserve
                                for piece in cls.intersect([window], current)]
            total = allocated = 0
            for interval in new_availability:
                total += interval.minutes
                target = total * allocation_percent // 100
                boundary = interval.start + timedelta(minutes=target - allocated)
                allocated = target
                if boundary > interval.start:
                    retained_normal.append(RecoveryInterval(interval.start, boundary))
                if boundary < interval.end:
                    retained_reserve.append(RecoveryInterval(boundary, interval.end))
            retained_normal.sort()
            retained_reserve.sort()

        return ReconciledCapacity(

            normal_windows=tuple(
                retained_normal
            ),

            reserve_windows=tuple(
                retained_reserve
            ),

            new_availability=tuple(
                new_availability
            ),

            removed_availability=tuple(
                removed_availability
            ),

            normal_minutes=(
                RecoveryFreeCapacity.total_minutes(
                    retained_normal
                )
            ),

            reserve_minutes=(
                RecoveryFreeCapacity.total_minutes(
                    retained_reserve
                )
            ),

            new_availability_minutes=(
                RecoveryFreeCapacity.total_minutes(
                    new_availability
                )
            ),

            removed_availability_minutes=(
                RecoveryFreeCapacity.total_minutes(
                    removed_availability
                )
            )

        )

    @staticmethod
    def build_provider(
        original_provider,
        reconciled
    ):

        provider = copy(original_provider)

        provider.normal_windows = [

            CapacityWindow(

                item.start,

                item.end,

                "NORMAL"

            )

            for item in reconciled.normal_windows

        ]

        provider.reserve_windows = [

            CapacityWindow(

                item.start,

                item.end,

                "RESERVE"

            )

            for item in reconciled.reserve_windows

        ]

        provider.intervals = [

            (item.start, item.end)

            for item in RecoveryFreeCapacity.merge(

                list(reconciled.normal_windows)

                + list(reconciled.reserve_windows)

            )

        ]

        provider._cache = {}

        return provider
