
from dataclasses import dataclass

from app.algorithms.recovery_free_capacity import (
    RecoveryInterval,
    RecoveryFreeCapacity
)


@dataclass(frozen=True)
class ReserveCapacityResult:

    original_reserve_minutes: int

    occupied_reserve_minutes: int

    elapsed_unused_minutes: int

    remaining_reserve_minutes: int

    free_intervals: tuple

    occupied_intervals: tuple


class ReserveCapacityLedger:

    def __init__(self, reserve_windows):

        self.reserve_windows = tuple(
            RecoveryFreeCapacity.merge([
                self.to_interval(window)
                for window in reserve_windows
            ])
        )

    @staticmethod
    def to_interval(block):

        interval = RecoveryInterval(
            block.start,
            block.end
        )

        for value in (
            interval.start,
            interval.end
        ):

            if value.second or value.microsecond:

                raise ValueError(
                    "Reserve intervals must use "
                    "whole-minute boundaries."
                )

        return interval

    def classify(self, block):

        interval = self.to_interval(block)

        if any(

            reserve.start <= interval.start

            and interval.end <= reserve.end

            for reserve in self.reserve_windows

        ):

            return "RESERVE"

        if any(

            interval.start < reserve.end

            and reserve.start < interval.end

            for reserve in self.reserve_windows

        ):

            raise ValueError(
                "Block crosses a reserve capacity boundary."
            )

        return "NORMAL"

    def calculate(
        self,
        occupied_blocks,
        now
    ):

        occupied = []

        for block in occupied_blocks:

            if block.kind not in (
                "STUDY",
                "BREAK",
                "RESERVE"
            ):

                raise ValueError(
                    "Invalid calendar block kind."
                )

            # Reserve placeholders are not
            # actual occupied study capacity.

            if block.kind == "RESERVE":

                continue

            if self.classify(block) == "RESERVE":

                occupied.append(
                    self.to_interval(block)
                )

        occupied.sort(
            key=lambda item: item.start
        )

        for first, second in zip(
            occupied,
            occupied[1:]
        ):

            if first.end > second.start:

                raise ValueError(
                    "Overlapping occupied reserve blocks."
                )

        occupied = (
            RecoveryFreeCapacity.merge(occupied)
        )

        free = (
            RecoveryFreeCapacity.find_free_intervals(

                normal_windows=self.reserve_windows,

                occupied_blocks=occupied,

                reserve_windows=(),

                now=now

            )
        )

        original_minutes = (
            RecoveryFreeCapacity.total_minutes(
                self.reserve_windows
            )
        )

        occupied_minutes = (
            RecoveryFreeCapacity.total_minutes(
                occupied
            )
        )

        remaining_minutes = (
            RecoveryFreeCapacity.total_minutes(
                free
            )
        )

        elapsed_unused = (

            original_minutes

            - occupied_minutes

            - remaining_minutes

        )

        if elapsed_unused < 0:

            raise ValueError(
                "Invalid reserve capacity accounting."
            )

        return ReserveCapacityResult(

            original_reserve_minutes=(
                original_minutes
            ),

            occupied_reserve_minutes=(
                occupied_minutes
            ),

            elapsed_unused_minutes=(
                elapsed_unused
            ),

            remaining_reserve_minutes=(
                remaining_minutes
            ),

            free_intervals=tuple(free),

            occupied_intervals=tuple(occupied)

        )
