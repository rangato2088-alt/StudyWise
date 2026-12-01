
from datetime import datetime, timezone


VALID_ALLOCATION_PERCENTAGES = {
    70, 80, 90, 100
}


# ========================================
# CONVERT MINUTES TO HOURS AND MINUTES
# ========================================

def format_duration(total_minutes):

    if (
        type(total_minutes) is not int
        or total_minutes < 0
    ):
        raise ValueError("Invalid duration.")

    hours, minutes = divmod(total_minutes, 60)

    return f"{hours}h {minutes:02d}m"


# ========================================
# NORMALIZE UTC DATETIME
# ========================================

def normalize_utc(value):

    if not isinstance(value, datetime):

        raise ValueError("Invalid datetime.")

    if value.tzinfo is None:

        return value.replace(tzinfo=timezone.utc)

    return value.astimezone(timezone.utc)


# ========================================
# MERGE OVERLAPPING AVAILABILITY
# ========================================

def merge_intervals(intervals):

    normalized = []

    for start, end in intervals:

        start = normalize_utc(start)
        end = normalize_utc(end)

        if end <= start:

            raise ValueError(
                "End time must be after start time."
            )

        normalized.append((start, end))

    normalized.sort(key=lambda item: item[0])

    merged = []

    for start, end in normalized:

        if not merged or start > merged[-1][1]:

            merged.append((start, end))

        else:

            previous_start, previous_end = merged[-1]

            merged[-1] = (
                previous_start,
                max(previous_end, end)
            )

    return merged


# ========================================
# REMOVE ALREADY ELAPSED STUDY TIME
# ========================================

def get_remaining_intervals(intervals, now=None):

    if now is None:

        now = datetime.now(timezone.utc)

    now = normalize_utc(now)

    remaining = []

    for start, end in merge_intervals(intervals):

        if end <= now:

            continue

        remaining.append(
            (max(start, now), end)
        )

    return remaining


# ========================================
# CALCULATE TOTAL AVAILABLE MINUTES
# ========================================

def calculate_available_minutes(
    intervals,
    remaining_only=False,
    now=None
):

    if remaining_only:

        windows = get_remaining_intervals(
            intervals,
            now
        )

    else:

        windows = merge_intervals(intervals)

    total_seconds = sum(
        (end - start).total_seconds()
        for start, end in windows
    )

    return int(total_seconds // 60)


# ========================================
# CALCULATE STUDY AND RESERVE CAPACITY
# ========================================

def calculate_capacity(
    total_minutes,
    allocation_percent
):

    if (
        type(total_minutes) is not int
        or total_minutes < 0
    ):

        raise ValueError(
            "Invalid available study minutes."
        )

    if (
        type(allocation_percent) is not int
        or allocation_percent
        not in VALID_ALLOCATION_PERCENTAGES
    ):

        raise ValueError(
            "Allocation must be 70, 80, 90 or 100."
        )

    normal_minutes = (
        total_minutes * allocation_percent
    ) // 100

    reserve_minutes = (
        total_minutes - normal_minutes
    )

    return {

        "total_minutes": total_minutes,

        "normal_minutes": normal_minutes,

        "reserve_minutes": reserve_minutes,

        "normal_percent": allocation_percent,

        "reserve_percent": 100 - allocation_percent,

        "total_display": format_duration(
            total_minutes
        ),

        "normal_display": format_duration(
            normal_minutes
        ),

        "reserve_display": format_duration(
            reserve_minutes
        )
    }


# ========================================
# BUILD COMPLETE CAPACITY SUMMARY
# ========================================

def build_capacity_summary(
    intervals,
    allocation_percent,
    remaining_only=False,
    now=None
):

    total_minutes = calculate_available_minutes(
        intervals,
        remaining_only=remaining_only,
        now=now
    )

    return calculate_capacity(
        total_minutes,
        allocation_percent
    )
