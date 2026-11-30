"""Settle elapsed reservations as part of a locked approval transaction."""
from collections import Counter
from uuid import NAMESPACE_URL, uuid5

from app.algorithms.study_timer import StudyTimer, TimerEvent
from app.services.schedule_persistence_service import execute


def occupied_intervals(events, now):
    """Return study and actual break intervals, excluding pauses."""
    events = tuple(events)
    result = StudyTimer.calculate(events, now=now)
    if result.state != "STOPPED":
        raise ValueError("Historical timer requires a finalized STOP event.")
    state = "NOT_STARTED"
    previous = None
    intervals = []
    for event in events:
        at = StudyTimer.normalize_datetime(event.occurred_at)
        if previous is not None and state in ("STUDYING", "ON_BREAK"):
            if previous < at:
                intervals.append((previous, at))
        state = StudyTimer.next_state(state, event.kind)
        previous = at
    return intervals


def occupied_minutes(intervals, start, end):
    """Clip, union, then floor once; never count overlapping activity twice."""
    if end <= start:
        raise ValueError("Invalid historical capacity interval.")
    clipped = sorted(
        (max(a, start), min(b, end))
        for a, b in intervals if max(a, start) < min(b, end)
    )
    merged = []
    for a, b in clipped:
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(b, merged[-1][1]))
        else:
            merged.append((a, b))
    return int(sum((b - a).total_seconds() for a, b in merged) // 60)


def load_verified_occupation(snapshot, historical, now):
    """Attribute only activity linked to blocks in the version being settled."""
    if not historical:
        return []
    start = min(item["block"].start for item in historical)
    end = max(item["block"].end for item in historical)
    sessions = execute("""
        SELECT ws.*, wl.verification_state, wl.actual_study_minutes,
               wl.actual_break_minutes
        FROM work_sessions ws
        JOIN approved_schedule_blocks ab
            ON ab.approved_block_id = ws.approved_block_id
        LEFT JOIN work_logs wl ON wl.session_id = ws.session_id
        WHERE ab.version_id = :version_id
          AND ws.opened_at_utc < :end
          AND (ws.closed_at_utc IS NULL OR ws.closed_at_utc > :start)
        ORDER BY ws.session_id
    """, {"version_id": snapshot["version_id"], "start": start,
          "end": end}).mappings().all()
    intervals = []
    for session in sessions:
        # Do not attribute sessions that occurred entirely in unbooked gaps.
        if not any(
            session["opened_at_utc"] < item["block"].end
            and (session["closed_at_utc"] is None
                 or session["closed_at_utc"] > item["block"].start)
            for item in historical
        ):
            continue
        if (session["session_state"] != "FINALIZED"
                or session["verification_state"] != "VERIFIED"
                or session["closed_at_utc"] is None):
            raise ValueError("Historical study activity requires reconciliation.")
        rows = execute("""
            SELECT event_kind, event_at_utc, event_state
            FROM timer_events WHERE session_id = :session_id
            ORDER BY event_at_utc, timer_event_id
        """, {"session_id": session["session_id"]}).mappings().all()
        if not rows or any(row["event_state"] != "VERIFIED" for row in rows):
            raise ValueError("Historical timer events require reconciliation.")
        events = [TimerEvent(row["event_kind"], row["event_at_utc"]) for row in rows]
        if (events[0].kind != "START" or events[-1].kind != "STOP"
                or events[0].occurred_at != session["opened_at_utc"]
                or events[-1].occurred_at != session["closed_at_utc"]):
            raise ValueError("Historical timer boundaries are inconsistent.")
        result = StudyTimer.calculate(events, now=now)
        if (result.study_minutes != session["actual_study_minutes"]
                or result.break_minutes != session["actual_break_minutes"]):
            raise ValueError("Historical work log does not match timer events.")
        intervals.extend(occupied_intervals(events, now))
    return intervals


def settle_historical_reservations(snapshot, now):
    """Caller holds student, period and active-version locks; never commits."""
    historical = [item for item in snapshot["historical"]
                  if item["block"].kind in ("STUDY", "BREAK")]
    occupation = load_verified_occupation(snapshot, historical, now)
    totals = {"consumed_minutes": 0, "expired_minutes": 0, "created_events": 0}
    for item in historical:
        block = item["block"]
        block_id = item["approved_block_id"]
        seconds = (block.end - block.start).total_seconds()
        if block.end > now or seconds <= 0 or seconds % 60:
            raise ValueError("Invalid elapsed reservation.")
        minutes = int(seconds // 60)
        events = execute("""
            SELECT le.*, cs.period_id, cs.initial_capacity_kind,
                   cs.start_at_utc AS segment_start,
                   cs.end_at_utc AS segment_end
            FROM capacity_ledger_events le
            JOIN capacity_segments cs ON cs.capacity_segment_id = le.capacity_segment_id
            WHERE le.approved_block_id = :block_id
            ORDER BY le.ledger_event_id FOR UPDATE
        """, {"block_id": block_id}).mappings().all()
        reservations = [row for row in events if row["event_kind"] == "RESERVED"]
        if len(reservations) != 1:
            raise ValueError("Historical reservation requires reconciliation.")
        reservation = reservations[0]
        segment_id = reservation["capacity_segment_id"]
        if (reservation["affected_minutes"] != minutes
                or reservation["period_id"] != snapshot["period_id"]
                or reservation["initial_capacity_kind"] != item["capacity_kind"]
                or reservation["segment_start"] > block.start
                or reservation["segment_end"] < block.end):
            raise ValueError("Historical reservation provenance mismatch.")
        consumed = occupied_minutes(occupation, block.start, block.end)
        expired = minutes - consumed
        expected = {kind: value for kind, value in (
            ("CONSUMED", consumed), ("EXPIRED", expired)) if value > 0}
        existing = [row for row in events if row["event_kind"] != "RESERVED"]
        if existing:
            actual = Counter((row["event_kind"], row["affected_minutes"],
                              row["capacity_segment_id"]) for row in existing)
            required = Counter((kind, value, segment_id) for kind, value in expected.items())
            if actual != required:
                raise ValueError("Historical ledger settlement requires reconciliation.")
        else:
            for kind, value in expected.items():
                key = str(uuid5(NAMESPACE_URL,
                    f"studywise:capacity:{kind.lower()}:{segment_id}:{block_id}"))
                execute("""
                    INSERT INTO capacity_ledger_events (
                        capacity_segment_id, approved_block_id, event_key,
                        event_kind, affected_minutes, occurred_at_utc, reason
                    ) VALUES (:segment, :block, :key, :kind, :minutes, :now, :reason)
                """, {"segment": segment_id, "block": block_id, "key": key,
                      "kind": kind, "minutes": value, "now": now,
                      "reason": ("Verified activity within elapsed reservation."
                                 if kind == "CONSUMED" else
                                 "Elapsed reservation without attributed verified activity.")})
                totals["created_events"] += 1
        totals["consumed_minutes"] += consumed
        totals["expired_minutes"] += expired
    return totals
