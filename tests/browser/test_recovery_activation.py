
import re
import pytest

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from flask import current_app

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

from app.services.schedule_persistence_service import (
    execute
)

from app.services.schedule_approval_service import (
    get_schedule_version_history
)

from app.services.recovery_approval_service import (
    approve_recovery_proposal
)


# ========================================
# STUDENT APPROVAL WORKFLOW
# ========================================

def test_student_can_approve_recovery(
    browser_student,
    logged_in_page
):

    old_version = active_version(browser_student)

    proposal_id = generate(browser_student)

    open_recovery(
        logged_in_page,
        proposal_id
    )

    expect(
        logged_in_page.get_by_test_id(
            "recovery-approve"
        )
    ).to_be_enabled()

    logged_in_page.get_by_test_id(
        "recovery-approve"
    ).click()

    expect(logged_in_page).to_have_url(

        re.compile(
            rf"/schedules/{browser_student['period_id']}/$"
        )

    )

    db.session.rollback()

    assert active_version(
        browser_student
    ) != old_version

    assert proposal(

        browser_student,
        proposal_id

    )["proposal_status"] == "APPROVED"


def test_outdated_approval_button_disabled(
    browser_student,
    logged_in_page
):

    proposal_id = generate(browser_student)

    mark_changed(browser_student)

    open_recovery(
        logged_in_page,
        proposal_id
    )

    expect(
        logged_in_page.get_by_test_id(
            "recovery-approve"
        )
    ).to_be_disabled()


def test_approved_proposal_has_no_approval_form(
    browser_student,
    logged_in_page
):

    proposal_id = generate(browser_student)

    approve(
        browser_student,
        proposal_id
    )

    open_recovery(
        logged_in_page,
        proposal_id
    )

    expect(

        logged_in_page.get_by_test_id(
            "recovery-approval-form"
        )

    ).to_have_count(0)


# ========================================
# SERVER-SIDE APPROVAL PROTECTION
# ========================================

def test_outdated_direct_approval_rejected(
    browser_student,
    logged_in_page
):

    proposal_id = generate(browser_student)

    old_version = active_version(browser_student)

    open_recovery(
        logged_in_page,
        proposal_id
    )

    token = logged_in_page.locator(

        '[data-testid="recovery-approval-form"] '
        'input[name="csrf_token"]'

    ).input_value()

    url = logged_in_page.url + "/approve"

    mark_changed(browser_student)

    logged_in_page.request.post(

        url,

        form={"csrf_token": token}

    )

    db.session.rollback()

    assert active_version(
        browser_student
    ) == old_version

    assert proposal(

        browser_student,
        proposal_id

    )["proposal_status"] != "APPROVED"


def test_approval_without_csrf_rejected(
    browser_student,
    logged_in_page
):

    proposal_id = generate(browser_student)

    old_version = active_version(browser_student)

    open_recovery(
        logged_in_page,
        proposal_id
    )

    response = logged_in_page.request.post(

        logged_in_page.url + "/approve",

        form={}

    )

    assert response.status == 400

    db.session.rollback()

    assert active_version(
        browser_student
    ) == old_version

    assert proposal(

        browser_student,
        proposal_id

    )["proposal_status"] == "READY"


# ========================================
# CONCURRENT DATABASE APPROVAL
# ========================================

def test_concurrent_approval_only_one_succeeds(
    browser_student
):

    proposal_id = generate(browser_student)

    user_id = browser_student["user_id"]

    period_id = browser_student["period_id"]

    application = current_app._get_current_object()

    db.session.rollback()

    barrier = Barrier(2)

    def worker():

        with application.app_context():

            try:

                barrier.wait(timeout=15)

                version_id = approve_recovery_proposal(

                    user_id,

                    proposal_id

                )

                return ("APPROVED", version_id)

            except ValueError as error:

                return ("REJECTED", str(error))

            finally:

                db.session.remove()

    with ThreadPoolExecutor(max_workers=2) as pool:

        first = pool.submit(worker)

        second = pool.submit(worker)

        results = [

            first.result(timeout=60),

            second.result(timeout=60)

        ]

    assert sorted(

        result[0] for result in results

    ) == ["APPROVED", "REJECTED"]

    db.session.rollback()

    history = get_schedule_version_history(

        user_id,

        period_id

    )

    assert len(history) == 2

    assert sum(

        row["superseded_at_utc"] is None

        for row in history

    ) == 1

    assert proposal(

        browser_student,

        proposal_id

    )["proposal_status"] == "APPROVED"

    events = get_events(browser_student)

    keys = [

        row["event_key"]

        for row in events

    ]

    assert len(keys) == len(set(keys))

    signs = {

        "RESERVED": 1,

        "RELEASED": -1,

        "CONSUMED": -1,

        "EXPIRED": -1

    }

    balance = sum(

        signs[row["event_kind"]]

        * row["affected_minutes"]

        for row in events

    )

    assert balance == 70
