"""Internal transaction helpers; no public endpoint or independent commit."""
from app.services.planning_period_service import lock_student
from app.services.schedule_persistence_service import execute, utc_now, lock_schedule_period
from app.services.schedule_lock_service import get_locked_blocks


def positive_id(value):
    if type(value) is not int or value <= 0:
        raise ValueError('Invalid identifier.')
    return value


def stage_explicit_postponement(user_id, approved_block_id, *, confirmed=False):
    """Stage evidence BEFORE replacing the calendar. Caller MUST roll back unless
    the explicitly requested move to a later time is successfully approved.
    Not a standalone postponement action. Caller owns the transaction.
    """
    positive_id(user_id); positive_id(approved_block_id)
    if confirmed is not True:
        raise ValueError('Explicit postponement confirmation required.')
    lock_student(user_id)
    args = {'user_id': user_id, 'block_id': approved_block_id}
    owner = execute('''SELECT pp.period_id FROM approved_schedule_blocks ab
        JOIN approved_schedule_versions av ON av.version_id=ab.version_id
        JOIN planning_periods pp ON pp.period_id=av.period_id
        WHERE ab.approved_block_id=:block_id AND pp.user_id=:user_id
        FOR UPDATE''', args).mappings().one_or_none()
    if owner is None:
        raise ValueError('Owned calendar block not found.')
    period_id = owner['period_id']
    period = lock_schedule_period(user_id, period_id)
    if period['period_status'] != 'ACTIVE':
        raise ValueError('Active planning period required.')
    row = execute('''SELECT ab.*, av.superseded_at_utc, et.progress_state,
        et.remaining_focus_minutes, mt.deleted_at_utc, mt.user_id AS task_owner,
        EXISTS (SELECT 1 FROM work_sessions ws WHERE ws.approved_block_id=ab.approved_block_id) AS has_activity
        FROM approved_schedule_blocks ab
        JOIN approved_schedule_versions av ON av.version_id=ab.version_id
        JOIN executable_tasks et ON et.task_id=ab.task_id
        JOIN main_tasks mt ON mt.main_task_id=et.main_task_id
        WHERE ab.approved_block_id=:block_id FOR UPDATE''', args).mappings().one_or_none()
    now = utc_now()
    if (row is None or row['task_owner'] != user_id or row['block_kind'] != 'STUDY'
            or row['superseded_at_utc'] is not None or row['start_at_utc'] <= now
            or row['deleted_at_utc'] is not None or row['progress_state'] == 'COMPLETED'
            or row['remaining_focus_minutes'] <= 0 or row['has_activity']):
        raise ValueError('Block cannot be postponed.')
    if any(b['approved_block_id'] == approved_block_id for b in get_locked_blocks(user_id, period_id)):
        raise ValueError('Locked block cannot be postponed.')
    existing = execute('''SELECT postponement_event_id FROM task_postponement_events
        WHERE approved_block_id=:block_id FOR UPDATE''', args).scalar_one_or_none()
    if existing is not None:
        return existing
    return execute('''INSERT INTO task_postponement_events (approved_block_id,event_at_utc)
        VALUES (:block_id,:now)''', {**args,'now':now}).lastrowid


def collect_postponement_evidence(user_id):
    """Internal collector; caller enforces consent and paid access before use.
    Ignore staged events until their calendar version has been superseded.
    """
    positive_id(user_id)
    return tuple(dict(row) for row in execute('''SELECT pe.postponement_event_id AS event_id,
        pp.user_id, ab.task_id, pe.event_at_utc AS postponed_at_utc,
        'EXPLICIT_POSTPONEMENT' AS event_kind
        FROM task_postponement_events pe
        JOIN approved_schedule_blocks ab ON ab.approved_block_id=pe.approved_block_id
        JOIN approved_schedule_versions av ON av.version_id=ab.version_id
        JOIN planning_periods pp ON pp.period_id=av.period_id
        JOIN executable_tasks et ON et.task_id=ab.task_id
        JOIN main_tasks mt ON mt.main_task_id=et.main_task_id
        WHERE pp.user_id=:user_id AND mt.user_id=:user_id
          AND mt.deleted_at_utc IS NULL AND ab.block_kind='STUDY'
          AND av.superseded_at_utc IS NOT NULL
          AND pe.event_at_utc <= av.superseded_at_utc
          AND pe.event_at_utc < ab.start_at_utc
          AND pe.event_at_utc <= :now
        ORDER BY pe.event_at_utc,pe.postponement_event_id''',
        {'user_id':user_id,'now':utc_now()}).mappings().all())
