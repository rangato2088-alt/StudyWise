
import re

from playwright.sync_api import expect

from test_study_progress_browser import (
    app,
    students,
    browser_student,
    logged_in_page
)

from app.extensions import db

from app.services.schedule_persistence_service import (
    execute
)


def test_work_log_correction_workflow(
    logged_in_page,
    live_server,
    browser_student
):

    page = logged_in_page

    student = browser_student

    # Create a normal study session.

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

    page.get_by_role(
        "button",
        name="Stop session",
        exact=True
    ).click()

    expect(page).to_have_url(
        re.compile(r"/study-progress/\d+$")
    )

    page.locator(
        'input[name="outcome"][value="PARTIAL"]'
    ).check()

    page.locator("#remaining_minutes_hours").fill("0")
    page.locator("#remaining_minutes_minutes").fill("35")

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

    print("CHECK 1 PASSED: Initial study log created")

    # Read the original work log.

    db.session.rollback()

    original = dict(execute("""
        SELECT wl.*
        FROM work_logs wl
        JOIN work_sessions ws
            ON ws.session_id = wl.session_id
        WHERE ws.task_id = :task_id
    """, {

        "task_id": student["task_id"]

    }).mappings().one())

    db.session.rollback()

    log_id = original["work_log_id"]

    # Open correction interface.

    page.goto(
        f"{live_server}/study-history/"
    )

    page.get_by_role(
        "link",
        name="Correct progress",
        exact=True
    ).click()

    expect(
        page.get_by_role(
            "heading",
            name="Correct study progress",
            exact=True
        )
    ).to_be_visible()

    print("CHECK 2 PASSED: Correction interface")

    # Verify recorded durations cannot be edited.

    expect(
        page.locator("#recorded-focus")
    ).to_have_text(
        f'{original["actual_study_minutes"]}m'
    )

    expect(
        page.locator("#recorded-breaks")
    ).to_have_text(
        f'{original["actual_break_minutes"]}m'
    )

    expect(
        page.locator(
            'input[name="actual_study_minutes"]'
        )
    ).to_have_count(0)

    expect(
        page.locator(
            'input[name="actual_break_minutes"]'
        )
    ).to_have_count(0)

    print("CHECK 3 PASSED: Recorded durations protected")

    # Verify the completed outcome preview.

    page.locator(
        'input[name="outcome"][value="COMPLETED"]'
    ).check()

    expect(
        page.locator("#updated-workload")
    ).to_have_text("0 minutes")

    expect(
        page.locator("#remaining_minutes_minutes")
    ).to_be_hidden()

    print("CHECK 4 PASSED: Completed outcome preview")

    # Correct the remaining workload.

    page.locator(
        'input[name="outcome"][value="PARTIAL"]'
    ).check()

    page.locator("#remaining_minutes_hours").fill("0")
    page.locator("#remaining_minutes_minutes").fill("20")

    expect(
        page.locator("#updated-workload")
    ).to_have_text("20 minutes")

    page.locator("#student_note").fill(
        "Corrected study notes."
    )

    page.locator("#change_note").fill(
        "Corrected academic workload estimate."
    )

    correction_url = page.url

    csrf_token = page.locator(
        '#progress-form input[name="csrf_token"]'
    ).input_value()

    page.get_by_role(
        "button",
        name="Save correction",
        exact=True
    ).click()

    expect(page).to_have_url(
        re.compile(r"/study-history/\d+/revisions$")
    )

    print("CHECK 5 PASSED: Correction saved")

    # Verify the academic task was updated.

    db.session.rollback()

    task = execute("""
        SELECT remaining_focus_minutes, progress_state
        FROM executable_tasks
        WHERE task_id = :task_id
    """, {

        "task_id": student["task_id"]

    }).mappings().one()

    assert task["remaining_focus_minutes"] == 20

    assert task["progress_state"] == "IN_PROGRESS"

    print("CHECK 6 PASSED: Academic workload updated")

    # Verify previous record was archived.

    revision = execute("""
        SELECT *
        FROM work_log_revisions
        WHERE work_log_id = :log_id
    """, {

        "log_id": log_id

    }).mappings().one()

    assert revision["revision_number"] == 1

    assert revision["remaining_work_minutes_after"] == 35

    assert revision["change_note"] == (
        "Corrected academic workload estimate."
    )

    expect(
        page.get_by_text(
            "Revision 1",
            exact=True
        )
    ).to_be_visible()

    expect(
        page.get_by_text(
            "Corrected academic workload estimate.",
            exact=True
        )
    ).to_be_visible()

    print("CHECK 7 PASSED: Revision history preserved")

    # Verify actual time was not modified.

    current = execute("""
        SELECT *
        FROM work_logs
        WHERE work_log_id = :log_id
    """, {

        "log_id": log_id

    }).mappings().one()

    assert current["actual_study_minutes"] == (
        original["actual_study_minutes"]
    )

    assert current["actual_break_minutes"] == (
        original["actual_break_minutes"]
    )

    assert current["student_note"] == (
        "Corrected study notes."
    )

    db.session.rollback()

    print("CHECK 8 PASSED: Actual timer duration unchanged")

    # Attempt a stale correction submission.

    response = page.request.post(

        correction_url,

        form={

            "csrf_token": csrf_token,

            "expected_revision": "0",

            "outcome": "PARTIAL",

            "remaining_minutes": "5",

            "change_note": "Stale browser submission."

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

    assert remaining == 20

    count = execute("""
        SELECT COUNT(*)
        FROM work_log_revisions
        WHERE work_log_id = :log_id
    """, {

        "log_id": log_id

    }).scalar()

    assert count == 1

    db.session.rollback()

    print("CHECK 9 PASSED: Stale correction rejected")

    # Verify calendar recovery warning.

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

    print("\nALL 10 CORRECTION BROWSER CHECKS PASSED.")
