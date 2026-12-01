
from dataclasses import dataclass
from datetime import datetime, timedelta


@dataclass(frozen=True, order=True)
class RecoveryInterval:

    start: datetime

    end: datetime

    def __post_init__(self):

        if self.end <= self.start:

            raise ValueError(
                "Invalid recovery interval."
            )

    @property
    def minutes(self):

        return int(
            (self.end - self.start).total_seconds()
            // 60
        )


class RecoveryFreeCapacity:

    @staticmethod
    def merge(intervals):

        ordered = sorted(
            intervals,
            key=lambda interval: interval.start
        )

        merged = []

        for interval in ordered:

            if not merged:

                merged.append(interval)

                continue

            previous = merged[-1]

            if interval.start <= previous.end:

                merged[-1] = RecoveryInterval(
                    previous.start,
                    max(previous.end, interval.end)
                )

            else:

                merged.append(interval)

        return merged

    @classmethod
    def subtract(cls, available, occupied):

        available = cls.merge(available)

        occupied = cls.merge(occupied)

        free = []

        for interval in available:

            cursor = interval.start

            for blocked in occupied:

                if blocked.end <= cursor:

                    continue

                if blocked.start >= interval.end:

                    break

                if blocked.start > cursor:

                    free.append(
                        RecoveryInterval(
                            cursor,
                            min(
                                blocked.start,
                                interval.end
                            )
                        )
                    )

                cursor = max(
                    cursor,
                    blocked.end
                )

                if cursor >= interval.end:

                    break

            if cursor < interval.end:

                free.append(
                    RecoveryInterval(
                        cursor,
                        interval.end
                    )
                )

        return free

    @staticmethod
    def ceil_minute(value):

        rounded = value.replace(
            second=0,
            microsecond=0
        )

        if rounded < value:

            rounded += timedelta(minutes=1)

        return rounded

    @staticmethod
    def floor_minute(value):

        return value.replace(
            second=0,
            microsecond=0
        )

    @classmethod
    def find_free_intervals(
        cls,
        normal_windows,
        occupied_blocks,
        reserve_windows,
        now,
        deadline=None
    ):

        future = []

        now = cls.ceil_minute(now)

        for interval in normal_windows:

            start = max(
                cls.ceil_minute(interval.start),
                now
            )

            end = cls.floor_minute(
                interval.end
            )

            if deadline is not None:

                end = min(
                    end,
                    cls.floor_minute(deadline)
                )

            if end > start:

                future.append(
                    RecoveryInterval(
                        start,
                        end
                    )
                )

        protected = []

        for interval in (
            list(occupied_blocks)
            + list(reserve_windows)
        ):

            protected.append(
                RecoveryInterval(

                    cls.floor_minute(
                        interval.start
                    ),

                    cls.ceil_minute(
                        interval.end
                    )

                )
            )

        return cls.subtract(
            future,
            protected
        )

    @staticmethod
    def total_minutes(intervals):

        merged = RecoveryFreeCapacity.merge(
            intervals
        )

        return sum(
            interval.minutes
            for interval in merged
        )

    @staticmethod
    def longest_interval_minutes(intervals):

        merged = RecoveryFreeCapacity.merge(
            intervals
        )

        return max(
            (
                interval.minutes
                for interval in merged
            ),
            default=0
        )

    @classmethod
    def summarize(cls, intervals):

        intervals = cls.merge(intervals)

        return {

            "interval_count": len(intervals),

            "ordinary_free_minutes": (
                cls.total_minutes(intervals)
            ),

            "longest_continuous_minutes": (
                cls.longest_interval_minutes(
                    intervals
                )
            )

        }
