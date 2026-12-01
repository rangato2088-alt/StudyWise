
import re

from datetime import (
    datetime,
    timedelta,
    time
)

import pytest

from playwright.sync_api import expect

from test_dependency_service import (
    app,
    students,
    make_task
)

from app.extensions import db

from app.models.user import User

from app.services.planning_period_service import (
    create_planning_period,
    get_student_today
)

from app.services.schedule_persistence_service import (
    execute,
    generate_and_save_proposal
)

from app.services.schedule_approval_service import (
    approve_schedule_proposal
)


# ========================================
# TEMPORARY BROWSER TEST STUDENT
# ========================================

@pytest.fixture
def browser_student(students, request):

    user_id = students[0]

    task_id = None

    period_id = None

    try:

        student = db.session.get(
            User,
            user_id
        )

        email = student.email

        execute("""
            INSERT INTO user_preferences (
                user_id,
                timezone_name,
                study_style,
                temporary_25_5_trial
            )
            VALUES (
                :user_id,
                'UTC',
                '25_5',
                FALSE
            )
            ON DUPLICATE KEY UPDATE
                timezone_name = 'UTC',
                study_style = '25_5',
                temporary_25_5_trial = FALSE
        """, {
            "user_id": user_id
        })

        execute("""
            INSERT INTO personalization_consents (
                user_id,
                consent_granted,
                explanation_version
            )
            VALUES (
                :user_id,
                FALSE,
                '1.0'
            )
        """, {
            "user_id": user_id
        })

        db.session.commit()

        title = "Browser Test Academic Task"

        main_id, task_id = make_task(
            user_id,
            title
        )

        # Create future availability so the
        # schedule cannot expire during testing.

        start_date = (
            get_student_today(user_id)
            + timedelta(days=7)
        )

        period = create_planning_period(

            user_id=user_id,

            start_date=start_date,

            length_kind="7_DAYS",

            allocation_percent=getattr(request, "param", 100)

        )

        period_id = period.period_id

        rule = execute("""
            INSERT INTO availability_rules (
                period_id,
                rule_kind,
                specific_local_date,
                start_local_time,
                end_local_time,
                is_enabled
            )
            VALUES (
                :period_id,
                'ONE_DATE',
                :local_date,
                '08:00:00',
                '11:00:00',
                TRUE
            )
        """, {

            "period_id": period_id,

            "local_date": start_date

        })

        execute("""
            INSERT INTO availability_occurrences (
                availability_rule_id,
                local_date,
                start_at_utc,
                end_at_utc
            )
            VALUES (
                :rule_id,
                :local_date,
                :start,
                :end
            )
        """, {

            "rule_id": rule.lastrowid,

            "local_date": start_date,

            "start": datetime.combine(
                start_date,
                time(8, 0)
            ),

            "end": datetime.combine(
                start_date,
                time(11, 0)
            )

        })

        db.session.commit()

        proposal_id = generate_and_save_proposal(
            user_id,
            period_id
        )

        approve_schedule_proposal(
            user_id,
            proposal_id
        )

        yield {

            "user_id": user_id,

            "email": email,

            "password": "StudyWise@Test2026!",

            "task_id": task_id,

            "period_id": period_id,

            "title": title

        }

    finally:

        db.session.rollback()

        if task_id is not None:

            params = {"task_id": task_id}

            execute("""
                DELETE wr
                FROM work_log_revisions wr
                JOIN work_logs wl
                    ON wl.work_log_id = wr.work_log_id
                JOIN work_sessions ws
                    ON ws.session_id = wl.session_id
                WHERE ws.task_id = :task_id
            """, params)

            execute("""
                DELETE wl
                FROM work_logs wl
                JOIN work_sessions ws
                    ON ws.session_id = wl.session_id
                WHERE ws.task_id = :task_id
            """, params)

            execute("""
                DELETE te
                FROM timer_events te
                JOIN work_sessions ws
                    ON ws.session_id = te.session_id
                WHERE ws.task_id = :task_id
            """, params)

            execute("""
                DELETE FROM work_sessions
                WHERE task_id = :task_id
            """, params)

        if period_id is not None:

            params = {"period_id": period_id}

            execute("""
                DELETE le
                FROM schedule_block_lock_events le
                JOIN approved_schedule_blocks ab
                    ON ab.approved_block_id = le.approved_block_id
                JOIN approved_schedule_versions av
                    ON av.version_id = ab.version_id
                WHERE av.period_id = :period_id
            """, params)

            execute("""
                DELETE ci
                FROM proposal_change_items ci
                JOIN schedule_proposals sp
                    ON sp.proposal_id = ci.proposal_id
                WHERE sp.period_id = :period_id
            """, params)

            # Remove capacity accounting before calendar blocks.
            execute("""
                DELETE le
                FROM capacity_ledger_events le
                JOIN capacity_segments cs
                    ON cs.capacity_segment_id = le.capacity_segment_id
                WHERE cs.period_id = :period_id
            """, {
                "period_id": period_id
            })

            execute("""
                DELETE FROM capacity_segments
                WHERE period_id = :period_id
            """, {
                "period_id": period_id
            })

            execute("""
                DELETE ab
                FROM approved_schedule_blocks ab
                JOIN approved_schedule_versions av
                    ON av.version_id = ab.version_id
                WHERE av.period_id = :period_id
            """, params)

            execute("""
                DELETE FROM approved_schedule_versions
                WHERE period_id = :period_id
            """, params)

            execute("""
                DELETE FROM deadline_risk_evaluations
                WHERE period_id = :period_id
            """, params)

            execute("""
                DELETE FROM schedule_proposals
                WHERE period_id = :period_id
            """, params)

        execute("""
            DELETE FROM personalization_consents
            WHERE user_id = :user_id
        """, {
            "user_id": user_id
        })

        db.session.commit()


# ========================================
# REUSABLE BROWSER LOGIN
# ========================================

@pytest.fixture
def logged_in_page(
    page,
    live_server,
    browser_student
):

    page.goto(
        f"{live_server}/auth/login"
    )

    page.locator(
        'input[name="email"]'
    ).fill(
        browser_student["email"]
    )

    page.locator(
        'input[name="password"]'
    ).fill(
        browser_student["password"]
    )

    page.get_by_role(

        "button",

        name=re.compile(
            r"login|log in|sign in",
            re.IGNORECASE
        )

    ).click()

    page.goto(
        f"{live_server}/study-timer/"
    )

    expect(page).to_have_url(
        re.compile(r"/study-timer/")
    )

    expect(
        page.locator("#task_id")
    ).to_be_visible()

    return page


# ========================================
# AUTOMATED END-TO-END TEST
# ========================================

def test_complete_progress_workflow(
    logged_in_page,
    live_server,
    browser_student
):

    page = logged_in_page

    student = browser_student

    # CHECK 1:
    # Pending review page opens.

    page.goto(
        f"{live_server}/study-progress/"
    )

    expect(
        page.get_by_role(
            "heading",
            name="Pending study reviews"
        )
    ).to_be_visible()

    print("CHECK 1 PASSED: Pending reviews page")


    # CHECK 2:
    # Start and stop a study session.

    page.goto(
        f"{live_server}/study-timer/"
    )

    page.locator("#task_id").select_option(
        str(student["task_id"])
    )

    page.get_by_role(
        "button",
        name="Start studying",
        exact=True
    ).click()

    expect(
        page.locator("#study-timer")
    ).to_be_visible()

    page.get_by_role(
        "button",
        name="Stop session",
        exact=True
    ).click()

    expect(page).to_have_url(
        re.compile(r"/study-progress/\d+$")
    )

    review_url = page.url

    print("CHECK 2 PASSED: Automatic review redirect")


    # CHECK 3:
    # Recorded durations are displayed.

    statistics = page.locator(
        ".timer-statistics"
    )

    for label in (
        "Actual focus",
        "Actual breaks",
        "Paused time"
    ):

        expect(
            statistics.get_by_text(
                label,
                exact=True
            )
        ).to_be_visible()

    for value in statistics.locator(
        "article strong"
    ).all():

        expect(value).to_have_text(
            re.compile(r"^\s*\d+m\s*$")
        )

    print("CHECK 3 PASSED: Recorded durations")


    # CHECK 4:
    # Partial outcome displays workload input.

    page.locator(
        'input[name="outcome"][value="PARTIAL"]'
    ).check()

    for field_id in ("#remaining_minutes_hours", "#remaining_minutes_minutes"):
        expect(page.locator(field_id)).to_be_visible()
        expect(page.locator(field_id)).to_be_enabled()

    print("CHECK 4 PASSED: Partial workload field")


    # CHECK 5:
    # Completed outcome previews zero.

    page.locator(
        'input[name="outcome"][value="COMPLETED"]'
    ).check()

    expect(
        page.locator("#updated-workload")
    ).to_have_text("0 minutes")

    for field_id in ("#remaining_minutes_hours", "#remaining_minutes_minutes"):
        expect(page.locator(field_id)).to_be_hidden()

    print("CHECK 5 PASSED: Completed workload preview")


    # CHECK 6:
    # Confirm partial progress.

    page.locator(
        'input[name="outcome"][value="PARTIAL"]'
    ).check()

    page.locator("#remaining_minutes_hours").fill("0")
    page.locator(
        "#remaining_minutes_minutes"
    ).fill("35")

    # The hidden total is the real value submitted to the backend.
    expect(page.locator("#remaining_minutes")).to_have_value("35")

    expect(
        page.locator("#updated-workload")
    ).to_have_text("35 minutes")

    page.locator(
        "#student_note"
    ).fill(
        "Automated browser progress test."
    )

    csrf_token = page.locator(
        '#progress-form input[name="csrf_token"]'
    ).input_value()

    page.get_by_role(
        "button",
        name="Confirm academic progress",
        exact=True
    ).click()

    expect(
        page.get_by_role(
            "heading",
            name="Progress recorded successfully"
        )
    ).to_be_visible()

    db.session.rollback()

    task = execute("""
        SELECT
            remaining_focus_minutes,
            progress_state
        FROM executable_tasks
        WHERE task_id = :task_id
    """, {
        "task_id": student["task_id"]
    }).mappings().one()

    assert task["remaining_focus_minutes"] == 35

    assert task["progress_state"] == "IN_PROGRESS"

    print("CHECK 6 PASSED: Database workload update")


    # CHECK 7:
    # Duplicate confirmation is prevented.

    expect(
        page.locator("#progress-form")
    ).to_have_count(0)

    response = page.request.post(

        review_url + "/confirm",

        form={

            "csrf_token": csrf_token,

            "outcome": "PARTIAL",

            "remaining_minutes": "10"

        }

    )

    assert response.status < 400

    db.session.rollback()

    remaining = execute("""
        SELECT remaining_focus_minutes
        FROM executable_tasks
        WHERE task_id = :task_id
    """, {
        "task_id": student["task_id"]
    }).scalar_one()

    assert remaining == 35

    log_count = execute("""
        SELECT COUNT(*)
        FROM work_logs wl
        JOIN work_sessions ws
            ON ws.session_id = wl.session_id
        WHERE ws.task_id = :task_id
    """, {
        "task_id": student["task_id"]
    }).scalar()

    assert log_count == 1

    print("CHECK 7 PASSED: Duplicate confirmation protection")


    # CHECK 8:
    # Confirmed session disappears from pending.

    page.goto(
        f"{live_server}/study-progress/"
    )

    expect(
        page.get_by_text(
            "No study sessions are awaiting confirmation."
        )
    ).to_be_visible()

    print("CHECK 8 PASSED: Pending review removed")


    # CHECK 9:
    # Dashboard reflects new workload.

    page.goto(
        f"{live_server}/academic-dashboard/"
    )

    workload_card = page.get_by_role(
        "region", name="Academic overview", exact=True
    ).get_by_role(
        "link", name=re.compile(r"^Remaining workload\b")
    )

    expect(
        workload_card.locator("strong")
    ).to_have_text(
        re.compile(r"0h\s+35m")
    )

    print("CHECK 9 PASSED: Dashboard workload updated")


    # CHECK 10:
    # Calendar displays recovery warning.

    page.goto(

        f"{live_server}/schedules/"
        f"{student['period_id']}/"

    )

    expect(
        page.locator(".schedule-warning")
    ).to_contain_text(
        "This schedule needs recovery."
    )

    print("CHECK 10 PASSED: Calendar recovery warning")

    print("\nALL 10 BROWSER CHECKS PASSED.")
