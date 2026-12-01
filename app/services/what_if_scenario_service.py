
from app.extensions import db

from app.services.planning_period_service import (
    lock_student
)

from app.services.schedule_persistence_service import (
    execute,
    lock_schedule_period,
    utc_now
)

from app.services.task_service import (
    validate_text
)


# ========================================
# VALIDATE SCENARIO IDENTITY
# ========================================

def validate_scenario_id(scenario_id):

    if type(scenario_id) is not int or scenario_id <= 0:

        raise ValueError(
            "Invalid scenario identifier."
        )


# ========================================
# CREATE WHAT-IF SCENARIO
# ========================================

def create_scenario(user_id, period_id, title):

    try:

        lock_student(user_id)

        lock_schedule_period(
            user_id,
            period_id
        )

        title = validate_text(
            title,
            "Scenario title",
            240
        )

        now = utc_now()

        inserted = execute("""
            INSERT INTO what_if_scenarios (
                period_id,
                title,
                scenario_status,
                created_at_utc,
                updated_at_utc
            )
            VALUES (
                :period_id,
                :title,
                'DRAFT',
                :now,
                :now
            )
        """, {

            "period_id": period_id,

            "title": title,

            "now": now

        })

        scenario_id = inserted.lastrowid

        db.session.commit()

        return scenario_id

    except Exception:

        db.session.rollback()

        raise


# ========================================
# GET OWNED SCENARIO
# ========================================

def get_scenario(user_id, scenario_id):

    validate_scenario_id(scenario_id)

    result = execute("""
        SELECT
            ws.*,
            pp.user_id,
            pp.period_status,
            pp.input_revision
        FROM what_if_scenarios ws
        JOIN planning_periods pp
            ON pp.period_id = ws.period_id
        WHERE ws.scenario_id = :scenario_id
          AND pp.user_id = :user_id
    """, {

        "scenario_id": scenario_id,

        "user_id": user_id

    }).mappings().one_or_none()

    if result is None:

        return None

    return dict(result)


# ========================================
# LIST STUDENT SCENARIOS
# ========================================

def get_scenarios(user_id, period_id):

    return [

        dict(row)

        for row in execute("""
            SELECT ws.*
            FROM what_if_scenarios ws
            JOIN planning_periods pp
                ON pp.period_id = ws.period_id
            WHERE ws.period_id = :period_id
              AND pp.user_id = :user_id
            ORDER BY
                ws.created_at_utc DESC,
                ws.scenario_id DESC
        """, {

            "period_id": period_id,

            "user_id": user_id

        }).mappings()

    ]


# ========================================
# LOCK OWNED SCENARIO
# ========================================

def lock_owned_scenario(user_id, scenario_id):

    validate_scenario_id(scenario_id)

    lock_student(user_id)

    reference = execute("""
        SELECT ws.period_id
        FROM what_if_scenarios ws
        JOIN planning_periods pp
            ON pp.period_id = ws.period_id
        WHERE ws.scenario_id = :scenario_id
          AND pp.user_id = :user_id
        FOR UPDATE
    """, {

        "scenario_id": scenario_id,

        "user_id": user_id

    }).mappings().one_or_none()

    if reference is None:

        raise ValueError(
            "Scenario not found."
        )

    period = lock_schedule_period(
        user_id,
        reference["period_id"]
    )

    scenario = execute("""
        SELECT *
        FROM what_if_scenarios
        WHERE scenario_id = :scenario_id
          AND period_id = :period_id
        FOR UPDATE
    """, {

        "scenario_id": scenario_id,

        "period_id": period["period_id"]

    }).mappings().one_or_none()

    if scenario is None:

        raise ValueError(
            "Scenario not found."
        )

    return period, scenario


# ========================================
# VALIDATE EDITABLE SCENARIO
# ========================================

def validate_editable_scenario(scenario):

    if scenario["scenario_status"] not in (
        "DRAFT",
        "PREVIEWED"
    ):

        raise ValueError(
            "Applied or discarded scenarios "
            "cannot be edited."
        )


# ========================================
# RENAME SCENARIO
# ========================================

def rename_scenario(user_id, scenario_id, title):

    try:

        period, scenario = lock_owned_scenario(
            user_id,
            scenario_id
        )

        validate_editable_scenario(scenario)

        title = validate_text(
            title,
            "Scenario title",
            240
        )

        if scenario["title"] != title:

            execute("""
                UPDATE what_if_scenarios
                SET title = :title,
                    updated_at_utc = :now
                WHERE scenario_id = :scenario_id
            """, {

                "scenario_id": scenario_id,

                "title": title,

                "now": utc_now()

            })

        db.session.commit()

        return scenario_id

    except Exception:

        db.session.rollback()

        raise


# ========================================
# INVALIDATE SCENARIO PREVIEWS
# ========================================

def invalidate_scenario_previews(
    scenario_id,
    period_id,
    now
):

    execute("""
        UPDATE schedule_proposals
        SET proposal_status = 'STALE',
            decided_at_utc = :now
        WHERE scenario_id = :scenario_id
          AND period_id = :period_id
          AND proposal_reason = 'WHAT_IF'
          AND proposal_status IN ('DRAFT', 'READY')
    """, {

        "scenario_id": scenario_id,

        "period_id": period_id,

        "now": now

    })


# ========================================
# DISCARD SCENARIO
# ========================================

def discard_scenario(user_id, scenario_id):

    try:

        period, scenario = lock_owned_scenario(
            user_id,
            scenario_id
        )

        validate_editable_scenario(scenario)

        now = utc_now()

        invalidate_scenario_previews(

            scenario_id,

            period["period_id"],

            now

        )

        execute("""
            UPDATE what_if_scenarios
            SET scenario_status = 'DISCARDED',
                updated_at_utc = :now
            WHERE scenario_id = :scenario_id
        """, {

            "scenario_id": scenario_id,

            "now": now

        })

        db.session.commit()

        return scenario_id

    except Exception:

        db.session.rollback()

        raise
