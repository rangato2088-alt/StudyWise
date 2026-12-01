
import re

from playwright.sync_api import expect

from test_study_progress_browser import (
    app,
    students,
    browser_student,
    logged_in_page
)


def test_study_history_workflow(
    logged_in_page,
    live_server,
    browser_student
):

    page = logged_in_page

    page.goto(
        f"{live_server}/study-history/"
    )

    expect(
        page.get_by_role(
            "heading",
            name="Study history",
            exact=True
        )
    ).to_be_visible()

    expect(
        page.locator("#verified-sessions")
    ).to_have_text("0")

    print("CHECK 1 PASSED: Empty study history")


    page.goto(
        f"{live_server}/study-timer/"
    )

    page.locator("#task_id").select_option(
        str(browser_student["task_id"])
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

    print("CHECK 2 PASSED: Study session confirmed")


    page.goto(
        f"{live_server}/study-history/"
    )

    expect(
        page.locator("#verified-sessions")
    ).to_have_text("1")

    expect(
        page.get_by_text(
            browser_student["title"],
            exact=True
        )
    ).to_be_visible()

    print("CHECK 3 PASSED: Study history updated")


    page.get_by_role(
        "link",
        name="Revision history",
        exact=True
    ).click()

    expect(
        page.get_by_role(
            "heading",
            name="Work log revision history"
        )
    ).to_be_visible()

    expect(
        page.get_by_text(
            "No corrections have been recorded"
        )
    ).to_be_visible()

    print("CHECK 4 PASSED: Revision history accessible")


    page.goto(
        f"{live_server}/academic-dashboard/"
    )

    # The sidebar has the same link label; test the dashboard CTA itself.
    dashboard_history_link = page.locator("#main-content").get_by_role(
        "link",
        name="Study history",
        exact=True
    )
    expect(dashboard_history_link).to_have_count(1)
    expect(dashboard_history_link).to_have_attribute("href", re.compile(r"/study-history/$"))
    dashboard_history_link.click()

    expect(page).to_have_url(
        re.compile(r"/study-history/$")
    )

    print("CHECK 5 PASSED: Dashboard navigation")

    print("ALL 5 STUDY HISTORY BROWSER CHECKS PASSED.")
