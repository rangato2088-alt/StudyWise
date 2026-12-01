
import re
import pytest

from playwright.sync_api import expect

from test_study_progress_browser import (
    app,
    students,
    browser_student,
    logged_in_page
)

from test_recovery_interface import (
    open_calendar,
    open_recovery
)

from test_recovery_approval_service import (
    generate,
    approve,
    proposal,
    active_version,
    get_events
)

from test_recovery_orchestration_service import (
    mark_changed
)

from app.extensions import db

from app.services.schedule_restore_service import (
    generate_restore_proposal
)

from app.services.schedule_approval_service import (
    get_schedule_version_history
)


@pytest.fixture
def previous(browser_student):

    version = active_version(browser_student)

    approve(
        browser_student,
        generate(browser_student)
    )

    return version


def restore(student, version):

    return generate_restore_proposal(
        student["user_id"],
        student["period_id"],
        version
    )


def test_previous_version_has_restore_button(
    browser_student,
    logged_in_page,
    previous
):

    open_calendar(logged_in_page, browser_student)
    logged_in_page.get_by_role("button", name=re.compile(r"Approved version history")).click()

    expect(
        logged_in_page.get_by_test_id(
            f"restore-version-{previous}"
        )
    ).to_be_visible()


def test_current_version_has_no_restore_button(
    browser_student,
    logged_in_page,
    previous
):

    current = active_version(browser_student)

    open_calendar(logged_in_page, browser_student)
    logged_in_page.get_by_role("button", name=re.compile(r"Approved version history")).click()

    expect(
        logged_in_page.get_by_test_id(
            f"restore-version-{current}"
        )
    ).to_have_count(0)


def test_generate_restoration_from_history(
    browser_student,
    logged_in_page,
    previous
):

    before = active_version(browser_student)

    db.session.rollback()

    open_calendar(logged_in_page, browser_student)
    logged_in_page.get_by_role("button", name=re.compile(r"Approved version history")).click()

    logged_in_page.get_by_test_id(
        f"restore-version-{previous}"
    ).get_by_role(
        "button",
        name="Restore version"
    ).click()

    expect(
        logged_in_page.get_by_test_id(
            "restore-summary"
        )
    ).to_be_visible()

    db.session.rollback()

    assert active_version(browser_student) == before


def test_restoration_summary_visible(
    browser_student,
    logged_in_page,
    previous
):

    proposal_id = restore(browser_student, previous)

    open_recovery(logged_in_page, proposal_id)

    expect(
        logged_in_page.get_by_role(
            "heading",
            name="Review your restoration proposal"
        )
    ).to_be_visible()

    expect(
        logged_in_page.get_by_test_id(
            "restore-summary"
        )
    ).to_contain_text("Matching historical blocks")

    expect(
        logged_in_page.get_by_test_id(
            "previous-calendar"
        )
    ).to_be_visible()

    expect(
        logged_in_page.get_by_test_id(
            "proposed-calendar"
        )
    ).to_be_visible()


def test_student_approves_restoration(
    browser_student,
    logged_in_page,
    previous
):

    proposal_id = restore(browser_student, previous)

    open_recovery(logged_in_page, proposal_id)

    logged_in_page.get_by_role(
        "button",
        name="Approve restoration",
        exact=True
    ).click()

    expect(logged_in_page).to_have_url(
        re.compile(
            rf"/schedules/{browser_student['period_id']}/$"
        )
    )

    db.session.rollback()

    history = get_schedule_version_history(
        browser_student["user_id"],
        browser_student["period_id"]
    )

    assert len(history) == 3

    assert history[0]["version_number"] == 3

    assert history[0]["superseded_at_utc"] is None

    assert proposal(
        browser_student, proposal_id
    )["proposal_status"] == "APPROVED"


def test_student_rejects_restoration(
    browser_student,
    logged_in_page,
    previous
):

    before = active_version(browser_student)

    proposal_id = restore(browser_student, previous)

    open_recovery(logged_in_page, proposal_id)

    logged_in_page.get_by_role(
        "button",
        name="Reject proposal"
    ).click()

    db.session.rollback()

    assert active_version(browser_student) == before

    assert proposal(
        browser_student, proposal_id
    )["proposal_status"] == "REJECTED"


def test_outdated_restoration_disabled(
    browser_student,
    logged_in_page,
    previous
):

    proposal_id = restore(browser_student, previous)

    mark_changed(browser_student)

    open_recovery(logged_in_page, proposal_id)

    expect(
        logged_in_page.get_by_test_id(
            "recovery-outdated"
        )
    ).to_be_visible()

    expect(
        logged_in_page.get_by_test_id(
            "recovery-approve"
        )
    ).to_be_disabled()


def test_restoration_without_csrf_rejected(
    browser_student,
    logged_in_page,
    previous
):

    open_calendar(logged_in_page, browser_student)
    logged_in_page.get_by_role("button", name=re.compile(r"Approved version history")).click()

    action = logged_in_page.get_by_test_id(
        f"restore-version-{previous}"
    ).get_attribute("action")

    from urllib.parse import urljoin

    response = logged_in_page.request.post(
        urljoin(logged_in_page.url, action),
        form={}
    )

    assert response.status == 400


def test_restoration_preview_preserves_ledger(
    browser_student,
    logged_in_page,
    previous
):

    before = get_events(browser_student)

    proposal_id = restore(browser_student, previous)

    open_recovery(logged_in_page, proposal_id)

    db.session.rollback()

    assert get_events(browser_student) == before
