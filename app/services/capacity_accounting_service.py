
import json

from datetime import datetime

from app.services.focus_capacity_service import (
    CapacityWindow
)

from app.services.schedule_persistence_service import (
    execute
)


def capture_capacity_snapshot(provider):

    segments = []

    for kind, windows in (

        ("NORMAL", provider.normal_windows),

        ("RESERVE", provider.reserve_windows)

    ):

        for window in windows:

            segments.append({

                "kind": kind,

                "start": window.start.isoformat(),

                "end": window.end.isoformat()

            })

    segments.sort(
        key=lambda item: item["start"]
    )

    validate_capacity_snapshot(segments)

    return segments


def validate_capacity_snapshot(segments):

    windows = []

    for segment in segments:

        kind = segment["kind"]

        if kind not in ("NORMAL", "RESERVE"):

            raise ValueError(
                "Invalid original capacity kind."
            )

        start = datetime.fromisoformat(
            segment["start"]
        )

        end = datetime.fromisoformat(
            segment["end"]
        )

        if (
            start.tzinfo is not None
            or end.tzinfo is not None
        ):

            raise ValueError(
                "Capacity timestamps must use UTC "
                "without timezone offsets."
            )

        if end <= start:

            raise ValueError(
                "Invalid capacity segment duration."
            )

        windows.append(
            CapacityWindow(
                start,
                end,
                kind
            )
        )

    windows.sort(
        key=lambda item: item.start
    )

    for first, second in zip(
        windows,
        windows[1:]
    ):

        if first.end > second.start:

            raise ValueError(
                "Original capacity segments overlap."
            )

    return windows


def get_capacity_segments(
    user_id,
    period_id
):

    records = execute("""
        SELECT cs.*
        FROM capacity_segments cs
        JOIN planning_periods pp
            ON pp.period_id = cs.period_id
        WHERE cs.period_id = :period_id
          AND pp.user_id = :user_id
        ORDER BY
            cs.start_at_utc,
            cs.capacity_segment_id
    """, {

        "user_id": user_id,

        "period_id": period_id

    }).mappings().all()

    return [
        dict(record)
        for record in records
    ]


def get_active_capacity_segments(user_id, period_id):
    """Only current capacity is eligible for new scheduling and reservations."""
    return [row for row in get_capacity_segments(user_id, period_id)
            if row['retired_at_utc'] is None]


def get_original_capacity(
    user_id,
    period_id
):

    records = get_active_capacity_segments(
        user_id,
        period_id
    )

    normal = []

    reserve = []

    for record in records:

        window = CapacityWindow(

            record["start_at_utc"],

            record["end_at_utc"],

            record["initial_capacity_kind"]

        )

        if window.kind == "NORMAL":

            normal.append(window)

        else:

            reserve.append(window)

    return {

        "normal_windows": tuple(normal),

        "reserve_windows": tuple(reserve),

        "normal_minutes": sum(
            window.minutes
            for window in normal
        ),

        "reserve_minutes": sum(
            window.minutes
            for window in reserve
        )

    }


def initialize_approved_capacity(
    user_id,
    period_id,
    proposal_id
):

    """
    Transaction-level helper.

    The caller must hold the student and planning
    period locks and control commit or rollback.
    """

    proposal = execute("""
        SELECT sp.*
        FROM schedule_proposals sp
        JOIN planning_periods pp
            ON pp.period_id = sp.period_id
        JOIN approved_schedule_versions av
            ON av.approved_proposal_id = sp.proposal_id
            AND av.period_id = sp.period_id
        WHERE sp.proposal_id = :proposal_id
          AND sp.period_id = :period_id
          AND pp.user_id = :user_id
          AND sp.proposal_reason = 'INITIAL'
          AND sp.proposal_status = 'APPROVED'
          AND av.version_number = 1
        FOR UPDATE
    """, {

        "proposal_id": proposal_id,

        "period_id": period_id,

        "user_id": user_id

    }).mappings().one_or_none()

    if proposal is None:

        raise ValueError(
            "Approved initial proposal not found."
        )

    summary = json.loads(
        proposal["summary"] or "{}"
    )

    if "original_capacity_snapshot" not in summary:

        raise ValueError(
            "Original capacity snapshot is unavailable. "
            "Legacy schedule reconciliation is required."
        )

    windows = validate_capacity_snapshot(

        summary["original_capacity_snapshot"]

    )

    existing = get_capacity_segments(

        user_id,

        period_id

    )

    if existing:

        expected = [

            (
                window.start,
                window.end,
                window.kind
            )

            for window in windows

        ]

        stored = [

            (
                row["start_at_utc"],
                row["end_at_utc"],
                row["initial_capacity_kind"]
            )

            for row in existing

        ]

        if stored != expected:

            raise ValueError(
                "Stored original capacity differs "
                "from the initial snapshot."
            )

        return get_original_capacity(
            user_id,
            period_id
        )

    for window in windows:

        execute("""
            INSERT INTO capacity_segments (
                period_id,
                source_availability_occurrence_id,
                start_at_utc,
                end_at_utc,
                initial_capacity_kind
            )
            VALUES (
                :period_id,
                NULL,
                :start,
                :end,
                :kind
            )
        """, {

            "period_id": period_id,

            "start": window.start,

            "end": window.end,

            "kind": window.kind

        })

    return get_original_capacity(

        user_id,

        period_id

    )



def record_approved_capacity_reservations(
    user_id,
    period_id,
    version_id
):

    from uuid import uuid5, NAMESPACE_URL

    version = execute("""
        SELECT av.version_id
        FROM approved_schedule_versions av
        JOIN planning_periods pp
            ON pp.period_id = av.period_id
        WHERE av.version_id = :version_id
          AND av.period_id = :period_id
          AND pp.user_id = :user_id
          AND av.superseded_at_utc IS NULL
        FOR UPDATE
    """, {

        "version_id": version_id,
        "period_id": period_id,
        "user_id": user_id

    }).mappings().one_or_none()

    if version is None:

        raise ValueError(
            "Active approved schedule not found."
        )

    segments = get_active_capacity_segments(

        user_id,
        period_id

    )

    if not segments:

        raise ValueError(
            "Original capacity has not been initialized."
        )

    blocks = execute("""
        SELECT *
        FROM approved_schedule_blocks
        WHERE version_id = :version_id
          AND block_kind IN ('STUDY', 'BREAK')
        ORDER BY start_at_utc, approved_block_id
    """, {

        "version_id": version_id

    }).mappings().all()

    created = 0

    for block in blocks:

        matching = [

            segment

            for segment in segments

            if (

                segment["start_at_utc"]
                <= block["start_at_utc"]

                and block["end_at_utc"]
                <= segment["end_at_utc"]

                and segment["initial_capacity_kind"]
                == block["original_capacity_kind"]

            )

        ]

        if len(matching) != 1:

            raise ValueError(
                "Approved block does not match "
                "its original capacity segment."
            )

        segment = matching[0]

        seconds = (

            block["end_at_utc"]
            - block["start_at_utc"]

        ).total_seconds()

        if seconds <= 0 or seconds % 60:

            raise ValueError(
                "Invalid capacity reservation duration."
            )

        minutes = int(seconds // 60)

        # Deterministic UUID prevents duplicate
        # reservation events during retries.

        event_key = str(uuid5(

            NAMESPACE_URL,

            "studywise:capacity:reserved:"
            f"{segment['capacity_segment_id']}:"
            f"{block['approved_block_id']}"

        ))

        existing = execute("""
            SELECT *
            FROM capacity_ledger_events
            WHERE event_key = :event_key
        """, {

            "event_key": event_key

        }).mappings().one_or_none()

        if existing is not None:

            if (

                existing["affected_minutes"] != minutes

                or existing["event_kind"] != "RESERVED"

                or existing["capacity_segment_id"]
                != segment["capacity_segment_id"]

                or existing["approved_block_id"]
                != block["approved_block_id"]

            ):

                raise ValueError(
                    "Conflicting capacity ledger event."
                )

            continue

        execute("""
            INSERT INTO capacity_ledger_events (
                capacity_segment_id,
                approved_block_id,
                event_key,
                event_kind,
                affected_minutes,
                reason
            )
            VALUES (
                :segment_id,
                :block_id,
                :event_key,
                'RESERVED',
                :minutes,
                :reason
            )
        """, {

            "segment_id": (
                segment["capacity_segment_id"]
            ),

            "block_id": block["approved_block_id"],

            "event_key": event_key,

            "minutes": minutes,

            "reason": (
                "Capacity booked by an approved schedule."
            )

        })

        created += 1

    return created


def stage_new_recovery_capacity(user_id, period_id, capacity):
    """Stage newly approved capacity only; caller owns locks and transaction."""
    from app.algorithms.recovery_capacity_reconciler import RecoveryCapacityReconciler
    from app.algorithms.recovery_free_capacity import RecoveryFreeCapacity

    additions = []
    for kind, windows in (("NORMAL", capacity.normal_windows),
                          ("RESERVE", capacity.reserve_windows)):
        for window in windows:
            for interval in RecoveryCapacityReconciler.intersect(
                    [window], capacity.new_availability):
                additions.append(CapacityWindow(interval.start, interval.end, kind))
    if RecoveryFreeCapacity.total_minutes(additions) != capacity.new_availability_minutes:
        raise ValueError("New recovery capacity is not fully classified.")
    existing = get_active_capacity_segments(user_id, period_id)
    # Never overwrite an existing segment, including its historical provenance.
    for window in additions:
        if any(row["start_at_utc"] < window.end and window.start < row["end_at_utc"]
               for row in existing):
            raise ValueError("New recovery capacity overlaps existing capacity.")
    validate_capacity_snapshot([
        {"kind": w.kind, "start": w.start.isoformat(), "end": w.end.isoformat()}
        for w in additions
    ])
    for window in additions:
        execute("""INSERT INTO capacity_segments
            (period_id, source_availability_occurrence_id, start_at_utc,
             end_at_utc, initial_capacity_kind)
            VALUES (:period, NULL, :start, :end, :kind)""",
            {"period": period_id, "start": window.start, "end": window.end,
             "kind": window.kind})
    return len(additions)
