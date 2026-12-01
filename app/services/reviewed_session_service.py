"""Read-only evidence for releasing an already-used future booking.

Work logs describe actual activity, not a debit against the future time slot.
The scheduler uses the latest confirmed remaining workload independently.
"""
from collections import defaultdict


def reviewed_block_ids(sessions, now):
    """A booking is reviewed only if every linked session has a verified log.

    Missing logs, unfinished sessions and invalid time boundaries fail closed.
    A future booking cannot have occupied its planned interval if all linked
    sessions are closed at or before now, and the booking starts after now.
    """
    grouped = defaultdict(list)
    for row in sessions:
        grouped[row['approved_block_id']].append(row)
    return frozenset(bid for bid, group in grouped.items() if all(
        row['session_state'] == 'FINALIZED'
        and row['verification_state'] == 'VERIFIED'
        and row['opened_at_utc'] is not None
        and row['closed_at_utc'] is not None
        and row['opened_at_utc'] <= row['closed_at_utc'] <= now
        for row in group))


def load_reviewed_block_ids(execute, version_id, now, *, lock=False):
    sql = """SELECT ws.approved_block_id, ws.session_state,
                    ws.opened_at_utc, ws.closed_at_utc, wl.verification_state
             FROM work_sessions ws
             JOIN approved_schedule_blocks ab ON ab.approved_block_id = ws.approved_block_id
             LEFT JOIN work_logs wl ON wl.session_id = ws.session_id
             WHERE ab.version_id = :version_id
               AND ab.end_at_utc > :now"""
    if lock:
        sql += ' FOR UPDATE'
    rows = execute(sql, {'version_id': version_id, 'now': now}).mappings().all()
    return reviewed_block_ids(rows, now)
