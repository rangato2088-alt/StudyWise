
from playwright.sync_api import expect

from test_study_progress_browser import (
    app,
    students,
    browser_student,
    logged_in_page
)

from app.extensions import db

from app.services.schedule_lock_service import (
    get_block_lock_status,
    get_lock_history
)

from app.services.schedule_persistence_service import (
    execute
)


def test_calendar_lock_workflow(
    logged_in_page,
    live_server,
    browser_student
):

    page = logged_in_page

    student = browser_student

    user_id = student["user_id"]

    calendar_url = (
        f"{live_server}/schedules/"
        f"{student['period_id']}/"
    )

    page.goto(calendar_url)

    forms = page.locator(
        ".calendar-lock-form"
    )

    assert forms.count() > 0

    form = forms.first

    block_id = int(
        form.get_attribute("data-block-id")
    )

    form = page.locator(
        f'.calendar-lock-form[data-block-id="{block_id}"]'
    )

    # CHECK 1:
    # Future study sessions have lock controls.

    expect(
        form.get_by_role(
            "button",
            name="Lock session",
            exact=True
        )
    ).to_be_visible()

    print("CHECK 1 PASSED: Lock controls available")


    # CHECK 2:
    # Breaks and reserve blocks have no lock controls.

    expect(
        page.locator(
            ".calendar-break .calendar-lock-form"
        )
    ).to_have_count(0)

    expect(
        page.locator(
            ".calendar-reserve .calendar-lock-form"
        )
    ).to_have_count(0)

    print("CHECK 2 PASSED: Non-study blocks protected")


    # Record original calendar times.

    db.session.rollback()

    params = {

        "block_id": block_id

    }

    query = """
        SELECT start_at_utc, end_at_utc
        FROM approved_schedule_blocks
        WHERE approved_block_id = :block_id
    """

    original_times = tuple(
        execute(query, params).one()
    )

    db.session.rollback()


    # CHECK 3:
    # Lock the selected session.

    form.get_by_role(
        "button",
        name="Lock session",
        exact=True
    ).click()

    expect(
        form.get_by_role(
            "button",
            name="Unlock session",
            exact=True
        )
    ).to_be_visible()

    print("CHECK 3 PASSED: Session locked")


    # CHECK 4:
    # Locked status is visible.

    block = form.locator(
        "xpath=ancestor::article"
    )

    expect(
        block.get_by_test_id(
            "locked-status"
        )
    ).to_be_visible()

    print("CHECK 4 PASSED: Lock indicator visible")


    # CHECK 5:
    # Lock is persisted in MySQL.

    db.session.rollback()

    status = get_block_lock_status(
        user_id,
        block_id
    )

    assert status["is_locked"]

    db.session.rollback()

    print("CHECK 5 PASSED: Database lock persisted")


    # CHECK 6:
    # Lock remains after browser refresh.

    page.reload()

    expect(
        form.get_by_role(
            "button",
            name="Unlock session",
            exact=True
        )
    ).to_be_visible()

    print("CHECK 6 PASSED: Lock restored after refresh")


    # CHECK 7:
    # Unlock the selected session.

    form.get_by_role(
        "button",
        name="Unlock session",
        exact=True
    ).click()

    expect(
        form.get_by_role(
            "button",
            name="Lock session",
            exact=True
        )
    ).to_be_visible()

    expect(
        block.get_by_test_id(
            "locked-status"
        )
    ).to_have_count(0)

    print("CHECK 7 PASSED: Session unlocked")


    # CHECK 8:
    # Both events are retained in the audit history.

    db.session.rollback()

    history = get_lock_history(
        user_id,
        block_id
    )

    assert [
        record["event_kind"]
        for record in history
    ] == [
        "UNLOCK",
        "LOCK"
    ]

    status = get_block_lock_status(
        user_id,
        block_id
    )

    assert not status["is_locked"]

    db.session.rollback()

    print("CHECK 8 PASSED: Lock audit history preserved")


    # CHECK 9:
    # Calendar times remain unchanged.

    current_times = tuple(
        execute(query, params).one()
    )

    assert current_times == original_times

    db.session.rollback()

    print("CHECK 9 PASSED: Original calendar preserved")


    # CHECK 10:
    # The session can still start normally.

    form.get_by_role(
        "button",
        name="Lock session",
        exact=True
    ).click()

    expect(
        block.get_by_role(
            "button",
            name="Start study",
            exact=True
        )
    ).to_be_visible()

    print("CHECK 10 PASSED: Study timer control preserved")

    print("\nALL 10 CALENDAR LOCK CHECKS PASSED.")
