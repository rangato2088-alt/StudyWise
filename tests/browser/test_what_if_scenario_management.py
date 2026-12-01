
import pytest

from test_study_progress_browser import (
    app,
    students,
    browser_student
)

from test_recovery_approval_service import (
    active_version,
    get_events
)

from app.extensions import db

from app.services.schedule_persistence_service import (
    execute
)

from app.services.what_if_scenario_service import (
    create_scenario,
    get_scenario,
    get_scenarios,
    rename_scenario,
    discard_scenario
)

from app.services import (
    what_if_scenario_service as service
)


# ========================================
# AUTOMATIC TEST CLEANUP
# ========================================

@pytest.fixture
def student(browser_student):

    try:

        yield browser_student

    finally:

        db.session.rollback()

        execute("""
            DELETE FROM schedule_proposals
            WHERE period_id = :period_id
              AND proposal_reason = 'WHAT_IF'
              AND scenario_id IS NOT NULL
        """, {
            "period_id": browser_student["period_id"]
        })

        execute("""
            DELETE FROM what_if_scenarios
            WHERE period_id = :period_id
        """, {
            "period_id": browser_student["period_id"]
        })

        db.session.commit()


# ========================================
# REUSABLE HELPERS
# ========================================

def create(student, title="What if I study more?"):

    return create_scenario(

        student["user_id"],

        student["period_id"],

        title

    )


def get(student, scenario_id):

    return get_scenario(
        student["user_id"],
        scenario_id
    )


def revision(student):

    return execute("""
        SELECT input_revision
        FROM planning_periods
        WHERE period_id = :period_id
    """, {
        "period_id": student["period_id"]
    }).scalar_one()


# ========================================
# SCENARIO CREATION
# ========================================

def test_create_draft_scenario(student):

    scenario_id = create(student)

    result = get(student, scenario_id)

    assert result["scenario_status"] == "DRAFT"

    assert result["period_id"] == student["period_id"]

    assert result["title"] == "What if I study more?"


def test_scenario_persists(student):

    scenario_id = create(student)

    db.session.remove()

    assert get(student, scenario_id) is not None


def test_scenario_title_normalized(student):

    scenario_id = create(
        student,
        "  Extra   study   time  "
    )

    assert get(
        student, scenario_id
    )["title"] == "Extra study time"


@pytest.mark.parametrize(
    "title",
    ["", "   ", None, 123, "A" * 241]
)
def test_invalid_scenario_title(student, title):

    with pytest.raises(ValueError):

        create(student, title)

    assert get_scenarios(

        student["user_id"],

        student["period_id"]

    ) == []


def test_multiple_scenarios(student):

    first = create(student, "More availability")

    second = create(student, "Less availability")

    records = get_scenarios(

        student["user_id"],

        student["period_id"]

    )

    assert len(records) == 2

    assert records[0]["scenario_id"] == second

    assert records[1]["scenario_id"] == first


# ========================================
# OWNERSHIP PROTECTION
# ========================================

def test_foreign_period_creation_rejected(
    student, students
):

    with pytest.raises(ValueError):

        create_scenario(

            students[1],

            student["period_id"],

            "Unauthorized scenario"

        )


def test_foreign_scenario_hidden(student, students):

    scenario_id = create(student)

    assert get_scenario(

        students[1],

        scenario_id

    ) is None


def test_foreign_scenario_list_empty(
    student, students
):

    create(student)

    assert get_scenarios(

        students[1],

        student["period_id"]

    ) == []


def test_foreign_rename_rejected(student, students):

    scenario_id = create(student)

    with pytest.raises(ValueError):

        rename_scenario(

            students[1],

            scenario_id,

            "Unauthorized change"

        )

    assert get(
        student, scenario_id
    )["title"] == "What if I study more?"


def test_foreign_discard_rejected(student, students):

    scenario_id = create(student)

    with pytest.raises(ValueError):

        discard_scenario(

            students[1],

            scenario_id

        )

    assert get(
        student, scenario_id
    )["scenario_status"] == "DRAFT"


# ========================================
# SCENARIO LIFECYCLE
# ========================================

def test_rename_scenario(student):

    scenario_id = create(student)

    rename_scenario(

        student["user_id"],

        scenario_id,

        "Updated study simulation"

    )

    assert get(
        student, scenario_id
    )["title"] == "Updated study simulation"


def test_discard_scenario(student):

    scenario_id = create(student)

    discard_scenario(

        student["user_id"],

        scenario_id

    )

    assert get(
        student, scenario_id
    )["scenario_status"] == "DISCARDED"


def test_discarded_scenario_cannot_be_renamed(student):

    scenario_id = create(student)

    discard_scenario(
        student["user_id"],
        scenario_id
    )

    with pytest.raises(ValueError):

        rename_scenario(

            student["user_id"],

            scenario_id,

            "Invalid edit"

        )


def test_applied_scenario_cannot_be_discarded(student):

    scenario_id = create(student)

    # Establish a terminal-state test fixture.
    execute("""
        UPDATE what_if_scenarios
        SET scenario_status = 'APPLIED'
        WHERE scenario_id = :scenario_id
    """, {
        "scenario_id": scenario_id
    })

    db.session.commit()

    with pytest.raises(ValueError):

        discard_scenario(

            student["user_id"],

            scenario_id

        )


def test_closed_period_rejected(student):

    execute("""
        UPDATE planning_periods
        SET period_status = 'CLOSED'
        WHERE period_id = :period_id
    """, {
        "period_id": student["period_id"]
    })

    db.session.commit()

    with pytest.raises(ValueError):

        create(student)


# ========================================
# ISOLATION PROTECTION
# ========================================

def test_scenario_preserves_planning_revision(student):

    before = revision(student)

    scenario_id = create(student)

    rename_scenario(

        student["user_id"],

        scenario_id,

        "New title"

    )

    discard_scenario(
        student["user_id"],
        scenario_id
    )

    assert revision(student) == before


def test_scenario_preserves_approved_calendar(student):

    before = active_version(student)

    scenario_id = create(student)

    discard_scenario(
        student["user_id"],
        scenario_id
    )

    assert active_version(student) == before


def test_scenario_preserves_capacity_ledger(student):

    before = get_events(student)

    scenario_id = create(student)

    discard_scenario(
        student["user_id"],
        scenario_id
    )

    assert get_events(student) == before


# ========================================
# TRANSACTION ROLLBACK
# ========================================

def test_failed_creation_rolls_back(
    student, monkeypatch
):

    original = service.execute

    def fail(sql, parameters=None):

        result = original(sql, parameters)

        if "INSERT INTO what_if_scenarios" in sql:

            raise RuntimeError(
                "Simulated scenario failure"
            )

        return result

    monkeypatch.setattr(
        service,
        "execute",
        fail
    )

    with pytest.raises(
        RuntimeError,
        match="Simulated scenario failure"
    ):

        create(student)

    assert get_scenarios(

        student["user_id"],

        student["period_id"]

    ) == []
