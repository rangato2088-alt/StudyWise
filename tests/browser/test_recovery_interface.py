
import pytest

from test_study_progress_browser import (
    app,
    students,
    browser_student,
    logged_in_page
)

from test_recovery_persistence_service import (
    generate,
    proposal,
    active_version
)

from test_recovery_orchestration_service import (
    mark_changed,
    count_ledger_events
)


from urllib.parse import urljoin


def open_calendar(page, student):

    url = urljoin(
        page.url,
        "/schedules/" + str(student["period_id"]) + "/"
    )

    page.goto(url)


def open_recovery(page, proposal_id):

    url = urljoin(
        page.url,
        "/schedules/proposal/" + str(proposal_id)
    )

    page.goto(url)


def test_recovery_button_visible(
    browser_student,
    logged_in_page
):

    open_calendar(
        logged_in_page,
        browser_student
    )

    assert logged_in_page.get_by_role(

        "button",

        name="Generate recovery proposal"

    ).is_visible()


def test_generate_recovery_from_calendar(
    browser_student,
    logged_in_page
):

    mark_changed(browser_student)

    open_calendar(
        logged_in_page,
        browser_student
    )

    logged_in_page.get_by_role(

        "button",

        name="Generate recovery proposal"

    ).click()

    from playwright.sync_api import expect

    expect(
        logged_in_page.get_by_test_id(
            "recovery-preview"
        )
    ).to_be_visible(timeout=10000)


def test_recovery_page_displays_comparison(
    browser_student,
    logged_in_page
):

    proposal_id = generate(
        browser_student
    )

    open_recovery(
        logged_in_page,
        proposal_id
    )

    assert logged_in_page.get_by_test_id(
        "previous-calendar"
    ).is_visible()

    assert logged_in_page.get_by_test_id(
        "proposed-calendar"
    ).is_visible()


def test_calendar_change_counts_visible(
    browser_student,
    logged_in_page
):

    proposal_id = generate(
        browser_student
    )

    open_recovery(
        logged_in_page,
        proposal_id
    )

    for kind in (
        "keep", "add", "move", "remove"
    ):

        assert logged_in_page.get_by_test_id(
            "change-" + kind
        ).is_visible()


def test_calendar_change_details_visible(
    browser_student,
    logged_in_page
):

    proposal_id = generate(
        browser_student
    )

    open_recovery(
        logged_in_page,
        proposal_id
    )

    assert logged_in_page.get_by_test_id(
        "recovery-change"
    ).count() > 0


def test_deadline_risks_visible(
    browser_student,
    logged_in_page
):

    proposal_id = generate(
        browser_student
    )

    open_recovery(
        logged_in_page,
        proposal_id
    )

    assert logged_in_page.get_by_test_id(
        "recovery-risks"
    ).is_visible()

    assert logged_in_page.get_by_text(
        "Recommended action:",
        exact=True
    ).first.is_visible()


def test_recovery_approval_enabled(
    browser_student,
    logged_in_page
):

    proposal_id = generate(
        browser_student
    )

    open_recovery(
        logged_in_page,
        proposal_id
    )

    assert logged_in_page.get_by_test_id(
        "recovery-approve"
    ).is_enabled()


def test_outdated_proposal_warning(
    browser_student,
    logged_in_page
):

    proposal_id = generate(
        browser_student
    )

    mark_changed(browser_student)

    open_recovery(
        logged_in_page,
        proposal_id
    )

    assert logged_in_page.get_by_test_id(
        "recovery-outdated"
    ).is_visible()


def test_preview_does_not_change_active_version(
    browser_student,
    logged_in_page
):

    version_id = active_version(
        browser_student
    )

    proposal_id = generate(
        browser_student
    )

    open_recovery(
        logged_in_page,
        proposal_id
    )

    assert active_version(
        browser_student
    ) == version_id


def test_preview_does_not_modify_capacity(
    browser_student,
    logged_in_page
):

    before = count_ledger_events(
        browser_student
    )

    proposal_id = generate(
        browser_student
    )

    open_recovery(
        logged_in_page,
        proposal_id
    )

    assert count_ledger_events(
        browser_student
    ) == before


def test_student_can_reject_recovery(
    browser_student,
    logged_in_page
):

    proposal_id = generate(
        browser_student
    )

    open_recovery(
        logged_in_page,
        proposal_id
    )

    logged_in_page.get_by_role(

        "button",

        name="Reject proposal"

    ).click()

    from app.extensions import db

    db.session.expire_all()

    db.session.rollback()

    result = proposal(
        browser_student,
        proposal_id
    )

    assert result["proposal_status"] == "REJECTED"


def test_comparison_has_no_study_timer_controls(
    browser_student,
    logged_in_page
):

    proposal_id = generate(
        browser_student
    )

    open_recovery(
        logged_in_page,
        proposal_id
    )

    assert logged_in_page.locator(
        ".calendar-start-form"
    ).count() == 0


def test_comparison_has_no_lock_controls(
    browser_student,
    logged_in_page
):

    proposal_id = generate(
        browser_student
    )

    open_recovery(
        logged_in_page,
        proposal_id
    )

    assert logged_in_page.locator(
        ".calendar-lock-form"
    ).count() == 0
