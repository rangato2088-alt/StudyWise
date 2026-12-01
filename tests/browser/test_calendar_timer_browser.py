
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


def test_calendar_timer_workflow(
    logged_in_page,
    live_server,
    browser_student
):

    page = logged_in_page

    student = browser_student

    calendar_url = (
        f"{live_server}/schedules/"
        f"{student['period_id']}/"
    )

    page.goto(calendar_url)

    expect(
        page.get_by_role(
            "heading",
            name="Approved schedule",
            exact=True
        )
    ).to_be_visible()

    print("CHECK 1 PASSED: Approved calendar accessible")

    study_buttons = page.locator(
        ".calendar-study"
    ).get_by_role(
        "button",
        name="Start study",
        exact=True
    )

    assert study_buttons.count() > 0

    print("CHECK 2 PASSED: Study controls available")

    expect(
        page.locator(
            ".calendar-break .calendar-start-form"
        )
    ).to_have_count(0)

    expect(
        page.locator(
            ".calendar-reserve .calendar-start-form"
        )
    ).to_have_count(0)

    print("CHECK 3 PASSED: Break and reserve protection")

    form = page.locator(
        ".calendar-start-form"
    ).first

    block_id = int(
        form.locator(
            'input[name="approved_block_id"]'
        ).input_value()
    )

    study_buttons.first.click()

    expect(
        page.locator("#study-timer")
    ).to_be_visible()

    expect(page).to_have_url(
        re.compile(r"/study-timer/session/\d+$")
    )

    session_id = int(
        page.url.rsplit("/", 1)[-1]
    )

    print("CHECK 4 PASSED: Timer started from calendar")

    db.session.rollback()

    session = execute("""
        SELECT
            task_id,
            approved_block_id,
            session_state
        FROM work_sessions
        WHERE session_id = :session_id
    """, {
        "session_id": session_id
    }).mappings().one()

    assert session["task_id"] == student["task_id"]

    assert session["approved_block_id"] == block_id

    assert session["session_state"] == "STARTED"

    db.session.rollback()

    print("CHECK 5 PASSED: Calendar association persisted")

    page.reload()

    expect(
        page.locator("#study-timer")
    ).to_be_visible()

    assert page.url.endswith(
        f"/session/{session_id}"
    )

    print("CHECK 6 PASSED: Timer restored after refresh")

    page.get_by_role(
        "button",
        name="Stop session",
        exact=True
    ).click()

    expect(page).to_have_url(
        re.compile(
            rf"/study-progress/{session_id}$"
        )
    )

    print("CHECK 7 PASSED: Progress review opened")

    page.locator(
        'input[name="outcome"][value="PARTIAL"]'
    ).check()

    page.locator("#remaining_minutes_hours").fill("0")
    page.locator("#remaining_minutes_minutes").fill("30")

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

    print("CHECK 8 PASSED: Progress saved")

    db.session.rollback()

    record = execute("""
        SELECT
            ws.approved_block_id,
            ws.session_state,
            wl.outcome,
            wl.remaining_work_minutes_after
        FROM work_sessions ws
        JOIN work_logs wl
            ON wl.session_id = ws.session_id
        WHERE ws.session_id = :session_id
    """, {
        "session_id": session_id
    }).mappings().one()

    assert record["approved_block_id"] == block_id

    assert record["session_state"] == "FINALIZED"

    assert record["outcome"] == "PARTIAL"

    assert record["remaining_work_minutes_after"] == 30

    db.session.rollback()

    print("CHECK 9 PASSED: Final work log linked to calendar")

    page.goto(calendar_url)

    expect(
        page.locator(".schedule-warning")
    ).to_contain_text(
        "This schedule needs recovery."
    )

    print("CHECK 10 PASSED: Calendar recovery notification")

    print("ALL 10 CALENDAR TIMER CHECKS PASSED.")


def test_proposal_preview_cannot_start_timer(
    logged_in_page,
    live_server,
    browser_student
):

    db.session.rollback()

    proposal_id = execute("""
        SELECT approved_proposal_id
        FROM approved_schedule_versions
        WHERE period_id = :period_id
          AND superseded_at_utc IS NULL
    """, {
        "period_id": browser_student["period_id"]
    }).scalar_one()

    db.session.rollback()

    logged_in_page.goto(
        f"{live_server}/schedules/proposal/{proposal_id}"
    )

    expect(
        logged_in_page.get_by_role(
            "heading",
            name="Proposed academic calendar"
        )
    ).to_be_visible()

    expect(
        logged_in_page.locator(".calendar-start-form")
    ).to_have_count(0)
