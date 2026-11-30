# TIMER_DEPENDENCY_PROTECTION
from app.services.dependency_service import (
    get_dependency_status
)


from uuid import UUID, uuid4

from app.extensions import db

from app.algorithms.study_timer import (
    StudyTimer,
    TimerEvent
)

from app.services.planning_period_service import (
    lock_student
)

from app.services.schedule_persistence_service import (
    execute,
    utc_now
)


OPEN_STATES = (
    "STARTED",
    "PAUSED"
)


# ========================================
# VALIDATE EVENT IDENTIFIER
# ========================================

def normalize_event_uuid(value=None):

    if value is None:

        return str(uuid4())

    try:

        return str(UUID(str(value)))

    except (ValueError, TypeError, AttributeError):

        raise ValueError(
            "Invalid timer event identifier."
        )


# ========================================
# TASK OWNERSHIP
# ========================================

def lock_owned_task(user_id, task_id):

    task = execute("""
        SELECT
            et.*,
            mt.title AS main_task_title
        FROM executable_tasks et
        JOIN main_tasks mt
            ON mt.main_task_id = et.main_task_id
        WHERE et.task_id = :task_id
          AND mt.user_id = :user_id
          AND mt.deleted_at_utc IS NULL
        FOR UPDATE
    """, {

        "task_id": task_id,

        "user_id": user_id

    }).mappings().one_or_none()

    if task is None:

        raise ValueError(
            "Academic task not found."
        )

    return task


# ========================================
# SESSION OWNERSHIP
# ========================================

def get_owned_session(
    user_id,
    session_id,
    lock=False
):

    sql = """
        SELECT
            ws.*,
            mt.title AS main_task_title,
            et.subtask_title
        FROM work_sessions ws
        JOIN executable_tasks et
            ON et.task_id = ws.task_id
        JOIN main_tasks mt
            ON mt.main_task_id = et.main_task_id
        WHERE ws.session_id = :session_id
          AND mt.user_id = :user_id
    """

    if lock:

        sql += " FOR UPDATE"

    return execute(sql, {

        "session_id": session_id,

        "user_id": user_id

    }).mappings().one_or_none()


# ========================================
# FIND ACTIVE TIMER
# ========================================

def get_active_session(
    user_id,
    lock=False
):

    sql = """
        SELECT ws.*
        FROM work_sessions ws
        JOIN executable_tasks et
            ON et.task_id = ws.task_id
        JOIN main_tasks mt
            ON mt.main_task_id = et.main_task_id
        WHERE mt.user_id = :user_id
          AND ws.session_state IN (
              'STARTED',
              'PAUSED'
          )
        ORDER BY ws.session_id DESC
    """

    if lock:

        sql += " FOR UPDATE"

    sessions = execute(sql, {

        "user_id": user_id

    }).mappings().all()

    if len(sessions) > 1:

        raise ValueError(
            "Conflicting active study sessions "
            "require review."
        )

    if sessions:

        return sessions[0]

    return None


# ========================================
# VALIDATE CALENDAR BLOCK
# ========================================

def validate_approved_block(
    user_id,
    task_id,
    approved_block_id
):

    if approved_block_id is None:

        return

    block = execute("""
        SELECT ab.approved_block_id
        FROM approved_schedule_blocks ab
        JOIN approved_schedule_versions av
            ON av.version_id = ab.version_id
        JOIN planning_periods pp
            ON pp.period_id = av.period_id
        WHERE ab.approved_block_id = :block_id
          AND ab.task_id = :task_id
          AND ab.block_kind = 'STUDY'
          AND pp.user_id = :user_id
          AND pp.period_status != 'CLOSED'
          AND av.superseded_at_utc IS NULL
        FOR UPDATE
    """, {

        "block_id": approved_block_id,

        "task_id": task_id,

        "user_id": user_id

    }).scalar_one_or_none()

    if block is None:

        raise ValueError(
            "Invalid approved study block."
        )


# ========================================
# RECORD TIMER EVENT
# ========================================

def save_timer_event(
    session_id,
    event_kind,
    event_uuid,
    now
):

    execute("""
        INSERT INTO timer_events (
            session_id,
            client_event_uuid,
            event_kind,
            event_at_utc,
            synced_at_utc,
            event_state
        )
        VALUES (
            :session_id,
            :event_uuid,
            :event_kind,
            :now,
            :now,
            'VERIFIED'
        )
    """, {

        "session_id": session_id,

        "event_uuid": event_uuid,

        "event_kind": event_kind,

        "now": now

    })


# ========================================
# LOAD PERSISTED EVENTS
# ========================================

def load_timer_events(session_id):

    records = execute("""
        SELECT
            event_kind,
            event_at_utc
        FROM timer_events
        WHERE session_id = :session_id
          AND event_state = 'VERIFIED'
        ORDER BY
            event_at_utc,
            timer_event_id
    """, {

        "session_id": session_id

    }).mappings().all()

    return [

        TimerEvent(

            kind=record["event_kind"],

            occurred_at=record["event_at_utc"]

        )

        for record in records

    ]


# ========================================
# START STUDY SESSION
# ========================================

def start_study_session(
    user_id,
    task_id,
    approved_block_id=None,
    event_uuid=None
):

    try:

        event_uuid = normalize_event_uuid(
            event_uuid
        )

        lock_student(user_id)

        task = lock_owned_task(
            user_id,
            task_id
        )

        # Safely handle retries of the same
        # start request.

        existing = execute("""
            SELECT ws.*
            FROM work_sessions ws
            JOIN timer_events te
                ON te.session_id = ws.session_id
            JOIN executable_tasks et
                ON et.task_id = ws.task_id
            JOIN main_tasks mt
                ON mt.main_task_id = et.main_task_id
            WHERE mt.user_id = :user_id
              AND te.client_event_uuid = :event_uuid
              AND te.event_kind = 'START'
        """, {

            "user_id": user_id,

            "event_uuid": event_uuid

        }).mappings().one_or_none()

        if existing is not None:

            if (
                existing["task_id"] != task_id

                or existing["approved_block_id"]
                != approved_block_id
            ):

                raise ValueError(
                    "Event identifier already used."
                )

            session_id = existing["session_id"]

            db.session.commit()

            return session_id

        if task["progress_state"] == "COMPLETED":

            raise ValueError(
                "Completed tasks cannot be started."
            )

        if task["remaining_focus_minutes"] <= 0:

            raise ValueError(
                "No remaining academic workload."
            )

        if get_active_session(
            user_id,
            lock=True
        ) is not None:

            raise ValueError(
                "Another study timer is already active."
            )

        dependency_status = get_dependency_status(
            user_id
        )

        if task_id not in dependency_status["ready_task_ids"]:

            raise ValueError(
                "Complete the academic prerequisites "
                "before starting this task."
            )

        validate_approved_block(
            user_id,
            task_id,
            approved_block_id
        )

        now = utc_now()

        inserted = execute("""
            INSERT INTO work_sessions (
                task_id,
                approved_block_id,
                session_state,
                opened_at_utc
            )
            VALUES (
                :task_id,
                :block_id,
                'STARTED',
                :now
            )
        """, {

            "task_id": task_id,

            "block_id": approved_block_id,

            "now": now

        })

        session_id = inserted.lastrowid

        save_timer_event(
            session_id,
            "START",
            event_uuid,
            now
        )

        db.session.commit()

        return session_id

    except Exception:

        db.session.rollback()

        raise


# ========================================
# GET CURRENT TIMER STATUS
# ========================================

def get_study_timer(
    user_id,
    session_id
):

    session = get_owned_session(
        user_id,
        session_id
    )

    if session is None:

        return None

    now = utc_now()

    events = load_timer_events(
        session_id
    )

    result = StudyTimer.calculate(
        events,
        now=now
    )

    title = session["main_task_title"]

    if session["subtask_title"]:

        title += " / " + session["subtask_title"]

    return {

        "session_id": session_id,

        "task_id": session["task_id"],

        "title": title,

        "approved_block_id": (
            session["approved_block_id"]
        ),

        "session_state": session["session_state"],

        "timer_state": result.state,

        "study_seconds": result.study_seconds,

        "break_seconds": result.break_seconds,

        "paused_seconds": result.paused_seconds,

        "study_minutes": result.study_minutes,

        "break_minutes": result.break_minutes,

        "paused_minutes": result.paused_minutes,

        "opened_at_utc": session["opened_at_utc"],

        "closed_at_utc": session["closed_at_utc"],

        "event_count": len(events),

        "needs_review": (
            session["session_state"]
            == "REVIEW_REQUIRED"
        )

    }


# ========================================
# APPLY TIMER EVENT
# ========================================

def apply_timer_event(
    user_id,
    session_id,
    event_kind,
    event_uuid=None
):

    try:

        event_uuid = normalize_event_uuid(
            event_uuid
        )

        allowed = {

            "PAUSE",

            "RESUME",

            "START_BREAK",

            "END_BREAK",

            "STOP"

        }

        if event_kind not in allowed:

            raise ValueError(
                "Unsupported timer event."
            )

        lock_student(user_id)

        session = get_owned_session(
            user_id,
            session_id,
            lock=True
        )

        if session is None:

            raise ValueError(
                "Study session not found."
            )

        # A repeated request must not create
        # another copy of the same event.

        existing = execute("""
            SELECT event_kind, event_state
            FROM timer_events
            WHERE session_id = :session_id
              AND client_event_uuid = :event_uuid
        """, {

            "session_id": session_id,

            "event_uuid": event_uuid

        }).mappings().one_or_none()

        if existing is not None:

            if (
                existing["event_kind"] != event_kind
                or existing["event_state"] != "VERIFIED"
            ):

                raise ValueError(
                    "Conflicting timer event."
                )

            db.session.commit()

            return get_study_timer(
                user_id,
                session_id
            )

        if session["session_state"] not in OPEN_STATES:

            raise ValueError(
                "Study session is not active."
            )

        now = utc_now()

        events = load_timer_events(
            session_id
        )

        if not events:

            raise ValueError(
                "Timer event history is missing."
            )

        # Validate the complete proposed history
        # before storing the new event.

        events.append(

            TimerEvent(

                kind=event_kind,

                occurred_at=now

            )

        )

        result = StudyTimer.calculate(

            events,

            now=now

        )

        save_timer_event(

            session_id,

            event_kind,

            event_uuid,

            now

        )

        # The database stores a simplified state.
        # Detailed timer state comes from events.

        state_mapping = {

            "STUDYING": "STARTED",

            "PAUSED": "PAUSED",

            "ON_BREAK": "STARTED",

            "STOPPED": "REVIEW_REQUIRED"

        }

        database_state = state_mapping[
            result.state
        ]

        execute("""
            UPDATE work_sessions
            SET session_state = :state,
                closed_at_utc = :closed_at
            WHERE session_id = :session_id
        """, {

            "session_id": session_id,

            "state": database_state,

            "closed_at": (

                now

                if result.state == "STOPPED"

                else None

            )

        })

        db.session.commit()

        return get_study_timer(

            user_id,

            session_id

        )

    except Exception:

        db.session.rollback()

        raise
