
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from app.algorithms.focus_capacity import (
    FocusCapacityCalculator
)


@dataclass(frozen=True)
class CapacityWindow:

    start: datetime
    end: datetime
    kind: str

    @property
    def minutes(self):

        return int(
            (self.end - self.start).total_seconds() // 60
        )


class DeadlineFocusCapacityProvider:

    def __init__(
        self,
        intervals,
        allocation_percent,
        pattern,
        now=None
    ):

        if now is None:

            now = datetime.now(timezone.utc)

        self.now = self.normalize_datetime(now)

        if (
            type(allocation_percent) is not int
            or allocation_percent not in (70, 80, 90, 100)
        ):

            raise ValueError(
                "Invalid allocation percentage."
            )

        FocusCapacityCalculator.validate_pattern(
            pattern
        )

        self.pattern = pattern

        self.allocation_percent = allocation_percent

        self.intervals = self.prepare_intervals(
            intervals
        )

        self.normal_windows = []

        self.reserve_windows = []

        self._cache = {}

        self.allocate_windows()


    # ========================================
    # NORMALIZE UTC DATETIMES
    # ========================================

    @staticmethod
    def normalize_datetime(value):

        if not isinstance(value, datetime):

            raise ValueError("Invalid datetime.")

        if value.utcoffset() is not None:

            value = value.astimezone(
                timezone.utc
            ).replace(tzinfo=None)

        return value


    # ========================================
    # MERGE AND CLIP AVAILABILITY
    # ========================================

    def prepare_intervals(self, intervals):

        prepared = []

        for start, end in intervals:

            start = self.normalize_datetime(start)

            end = self.normalize_datetime(end)

            if end <= start:

                raise ValueError(
                    "Invalid availability interval."
                )

            if end <= self.now:

                continue

            start = max(start, self.now)

            prepared.append((start, end))

        prepared.sort()

        merged = []

        for start, end in prepared:

            if not merged:

                merged.append((start, end))

                continue

            previous_start, previous_end = merged[-1]

            if start <= previous_end:

                merged[-1] = (

                    previous_start,

                    max(previous_end, end)

                )

            else:

                merged.append((start, end))

        return merged


    # ========================================
    # NORMAL AND RESERVE ALLOCATION
    # ========================================

    def allocate_windows(self):

        total_minutes = 0

        allocated_normal = 0

        for start, end in self.intervals:

            minutes = int(
                (end - start).total_seconds() // 60
            )

            if minutes <= 0:

                continue

            total_minutes += minutes

            target_normal = (

                total_minutes
                * self.allocation_percent

            ) // 100

            normal_minutes = (
                target_normal - allocated_normal
            )

            allocated_normal = target_normal

            normal_end = start + timedelta(
                minutes=normal_minutes
            )

            interval_end = start + timedelta(
                minutes=minutes
            )

            if normal_minutes > 0:

                self.normal_windows.append(

                    CapacityWindow(
                        start,
                        normal_end,
                        "NORMAL"
                    )

                )

            if normal_end < interval_end:

                self.reserve_windows.append(

                    CapacityWindow(
                        normal_end,
                        interval_end,
                        "RESERVE"
                    )

                )


    # ========================================
    # CLIP WINDOWS AT A DEADLINE
    # ========================================

    def minutes_before_deadline(
        self,
        windows,
        deadline=None
    ):

        if deadline is not None:

            deadline = self.normalize_datetime(
                deadline
            )

        durations = []

        for window in windows:

            end = window.end

            if deadline is not None:

                end = min(
                    end,
                    deadline
                )

            if end <= window.start:

                continue

            minutes = int(

                (
                    end - window.start
                ).total_seconds() // 60

            )

            if minutes > 0:

                durations.append(minutes)

        return durations


    # ========================================
    # USABLE FOCUS BEFORE DEADLINE
    # ========================================

    def get_focus_capacity(self, deadline=None):

        if deadline is not None:

            deadline = self.normalize_datetime(
                deadline
            )

        if deadline not in self._cache:

            durations = self.minutes_before_deadline(

                self.normal_windows,

                deadline

            )

            result = (
                FocusCapacityCalculator
                .calculate_intervals(
                    durations,
                    self.pattern
                )
            )

            self._cache[deadline] = (
                result.focus_minutes
            )

        return self._cache[deadline]


    # ========================================
    # CALLABLE CAPACITY PROVIDER
    # ========================================

    def __call__(self, deadline=None):

        return self.get_focus_capacity(
            deadline
        )


    # ========================================
    # RESERVE CAPACITY
    # ========================================

    def get_reserve_minutes(self, deadline=None):

        return sum(

            self.minutes_before_deadline(

                self.reserve_windows,

                deadline

            )

        )


    # ========================================
    # CAPACITY SUMMARY
    # ========================================

    def get_summary(self, deadline=None):

        durations = self.minutes_before_deadline(

            self.normal_windows,

            deadline

        )

        result = (
            FocusCapacityCalculator
            .calculate_intervals(
                durations,
                self.pattern
            )
        )

        reserve = self.get_reserve_minutes(
            deadline
        )

        return {

            "total_available_minutes":
                result.available_minutes + reserve,

            "normal_minutes":
                result.available_minutes,

            "reserve_minutes":
                reserve,

            "usable_focus_minutes":
                result.focus_minutes,

            "suggested_break_minutes":
                result.break_minutes,

            "unused_normal_minutes":
                result.unused_minutes,

            "study_session_count":
                result.study_session_count

        }


# ========================================
# BUILD PROVIDER FROM DATABASE OCCURRENCES
# ========================================

def build_focus_capacity_provider(
    occurrences,
    allocation_percent,
    study_style,
    temporary_trial=False,
    now=None
):

    pattern = FocusCapacityCalculator.get_pattern(

        study_style,

        temporary_trial

    )

    if pattern is None:

        raise ValueError(

            "Select a study style or accept "
            "the provisional study-style trial."

        )

    intervals = [

        (
            occurrence.start_at_utc,
            occurrence.end_at_utc
        )

        for occurrence in occurrences

    ]

    return DeadlineFocusCapacityProvider(

        intervals=intervals,

        allocation_percent=allocation_percent,

        pattern=pattern,

        now=now

    )
