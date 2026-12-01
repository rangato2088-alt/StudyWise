
import pytest

from test_recovery_persistence_service import (
    app,
    students,
    browser_student,
    generate,
    save,
    proposal,
    mark_changed,
    count_proposals,
    count_ledger_events
)

from test_recovery_orchestration_service import (
    preview,
    get_blocks
)

from app.services.schedule_persistence_service import (
    execute
)

from app.services import (
    recovery_persistence_service as recovery
)


def get_risk_records(student):

    return execute("""
        SELECT *
        FROM deadline_risk_evaluations
        WHERE period_id = :period_id
        ORDER BY risk_evaluation_id
    """, {

        "period_id": student["period_id"]

    }).mappings().all()


def increase_workload(student):

    execute("""
        UPDATE executable_tasks
        SET remaining_focus_minutes = 300
        WHERE task_id = :task_id
    """, {

        "task_id": student["task_id"]

    })

    mark_changed(student)


def test_preview_contains_deadline_risks(
    browser_student
):

    mark_changed(browser_student)

    result = preview(browser_student)

    assert result["deadline_risks"]

    assert "risk_counts" in result


def test_feasible_task_is_on_track(
    browser_student
):

    mark_changed(browser_student)

    result = preview(browser_student)

    risk = result["deadline_risks"][0]

    assert risk["risk_state"] == "ON_TRACK"

    assert risk["reason_code"] == "NONE"


def test_risk_counts_consistent(
    browser_student
):

    mark_changed(browser_student)

    result = preview(browser_student)

    assert sum(

        result["risk_counts"].values()

    ) == len(result["deadline_risks"])


def test_risk_workload_correct(browser_student):

    mark_changed(browser_student)

    result = preview(browser_student)

    risk = result["deadline_risks"][0]

    assert risk["required_minutes"] == 60

    assert risk["unallocated_minutes"] == 0


def test_insufficient_workload_not_on_track(
    browser_student
):

    increase_workload(browser_student)

    result = preview(browser_student)

    risk = result["deadline_risks"][0]

    assert risk["risk_state"] != "ON_TRACK"

    assert risk["unallocated_minutes"] > 0


def test_risk_recommendation_available(
    browser_student
):

    increase_workload(browser_student)

    result = preview(browser_student)

    assert result["deadline_risks"][0][
        "recommended_action"
    ]


def test_risks_saved_in_proposal_summary(
    browser_student
):

    result = proposal(

        browser_student,

        generate(browser_student)

    )

    assert result["summary"]["deadline_risks"]

    assert result["summary"]["risk_counts"]


def test_risk_database_records_created(
    browser_student
):

    before = len(
        get_risk_records(browser_student)
    )

    generate(browser_student)

    after = len(
        get_risk_records(browser_student)
    )

    assert after == before + 1


def test_saved_risk_matches_summary(
    browser_student
):

    result = proposal(

        browser_student,

        generate(browser_student)

    )

    evidence = result["summary"][
        "deadline_risks"
    ][0]

    saved = get_risk_records(
        browser_student
    )[-1]

    assert saved["task_id"] == evidence["task_id"]

    assert saved["risk_state"] == (
        evidence["risk_state"]
    )

    assert saved["reason_code"] == (
        evidence["reason_code"]
    )

    assert saved["remaining_minutes"] == (
        evidence["required_minutes"]
    )


def test_unplaced_workload_has_risk_evidence(
    browser_student
):

    increase_workload(browser_student)

    result = proposal(

        browser_student,

        save(browser_student)

    )

    evidence = result["summary"][
        "deadline_risks"
    ][0]

    unplaced = result["unplaced_tasks"][0]

    assert unplaced["reason_code"] == (
        evidence["unplaced_reason_code"]
    )

    assert unplaced["unplaced_minutes"] == (
        evidence["unallocated_minutes"]
    )


def test_preview_does_not_save_risks(
    browser_student
):

    mark_changed(browser_student)

    before = get_risk_records(
        browser_student
    )

    preview(browser_student)

    assert get_risk_records(
        browser_student
    ) == before


def test_risk_evaluation_does_not_change_calendar(
    browser_student
):

    before = get_blocks(browser_student)

    generate(browser_student)

    assert get_blocks(browser_student) == before


def test_risk_evaluation_does_not_change_ledger(
    browser_student
):

    before = count_ledger_events(
        browser_student
    )

    generate(browser_student)

    assert count_ledger_events(
        browser_student
    ) == before


def test_failed_risk_persistence_rolls_back(
    browser_student,
    monkeypatch
):

    mark_changed(browser_student)

    before_proposals = count_proposals(
        browser_student
    )

    before_risks = get_risk_records(
        browser_student
    )

    original = recovery.save_recovery_risk_evaluations

    def fail(*args, **kwargs):

        original(*args, **kwargs)

        raise RuntimeError(
            "Simulated risk persistence failure."
        )

    monkeypatch.setattr(

        recovery,

        "save_recovery_risk_evaluations",

        fail

    )

    with pytest.raises(

        RuntimeError,

        match="Simulated risk persistence failure"

    ):

        save(browser_student)

    assert count_proposals(
        browser_student
    ) == before_proposals

    assert get_risk_records(
        browser_student
    ) == before_risks


def test_previous_risk_evidence_preserved(
    browser_student
):

    first_id = generate(browser_student)

    before = proposal(

        browser_student,

        first_id

    )["summary"]["deadline_risks"]

    increase_workload(browser_student)

    save(browser_student)

    after = proposal(

        browser_student,

        first_id

    )["summary"]["deadline_risks"]

    assert before == after
