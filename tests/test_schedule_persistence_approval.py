
from datetime import timedelta
from types import SimpleNamespace

import pytest

from test_dependency_service import (
    app,
    students,
    tasks
)

from app.extensions import db

from app.algorithms.deadline_risk_analyzer import (
    DeadlineRisk
)

from app.services.planning_period_service import (
    create_planning_period,
    get_student_today
)

from app.services import schedule_persistence_service as persistence

from app.services import schedule_approval_service as approval


# ========================================
# TEMPORARY DATABASE TEST ENVIRONMENT
# ========================================

@pytest.fixture
def environment(students, tasks, monkeypatch):

    user_id = students[0]

    period = create_planning_period(
        user_id=user_id,
        start_date=(
            get_student_today(user_id)
            + timedelta(days=7)
        ),
        length_kind="14_DAYS",
        allocation_percent=80
    )

    period_id = period.period_id
    revision = period.input_revision

    task_id = tasks[0][1]

    start = persistence.utc_now() + timedelta(days=8)

    end = start + timedelta(minutes=25)

    reserve_start = end + timedelta(minutes=5)

    reserve_end = reserve_start + timedelta(minutes=10)

    risk = DeadlineRisk(
        task_id=task_id,
        deadline=None,
        required_minutes=60,
        scheduled_minutes=25,
        shortfall_minutes=35,
        warning_level="UNRESOLVED",
        reason="The scheduling search could not allocate all work.",
        recommended_action="Review available study time."
    )

    # Controlled algorithm output for database tests.

    def simulated_proposal(**kwargs):

        return {
            "input_revision": revision,
            "selected_strategy": "DYNAMIC_PRIORITY",
            "repair_improved": False,
            "repair_attempts": (),
            "capacity": {
                "normal_minutes": 40,
                "reserve_minutes": 10
            },
            "risk_counts": {
                "ON_TRACK": 0,
                "AT_RISK": 0,
                "OVERDUE": 0,
                "UNRESOLVED": 1
            },
            "pending_task_count": 1,
            "scheduled_focus_minutes": 25,
            "scheduled_break_minutes": 0,
            "unscheduled_focus_minutes": 35,
            "provisional_study_style": False,
            "sessions": [
                {
                    "task_id": task_id,
                    "kind": "STUDY",
                    "start_at_utc": start,
                    "end_at_utc": end
                }
            ],
            "deadline_risks": [risk],
            "remaining_minutes": {
                task_id: 35
            }
        }

    preference = SimpleNamespace(
        study_style="25_5",
        temporary_25_5_trial=False
    )

    class FakePreferenceQuery:

        def filter_by(self, **kwargs):
            return self

        def one(self):
            return preference

    class FakeCapacityProvider:


        @property
        def normal_windows(self):

            from app.services.focus_capacity_service import (
                CapacityWindow
            )

            from datetime import timedelta

            if not self.reserve_windows:

                raise ValueError(
                    "Expected mocked reserve availability."
                )

            reserve_start = self.reserve_windows[0].start

            return [

                CapacityWindow(

                    reserve_start - timedelta(minutes=120),

                    reserve_start,

                    "NORMAL"

                )

            ]

        reserve_windows = [
            SimpleNamespace(
                start=reserve_start,
                end=reserve_end
            )
        ]

        def __call__(self, deadline=None):
            return 35

    monkeypatch.setattr(
        persistence,
        "generate_schedule_proposal",
        simulated_proposal
    )

    monkeypatch.setattr(
        persistence,
        "UserPreference",
        SimpleNamespace(query=FakePreferenceQuery())
    )

    monkeypatch.setattr(
        persistence,
        "get_availability_occurrences",
        lambda *args: []
    )

    monkeypatch.setattr(
        persistence,
        "build_focus_capacity_provider",
        lambda **kwargs: FakeCapacityProvider()
    )

    data = SimpleNamespace(
        user_id=user_id,
        foreign_user_id=students[1],
        period_id=period_id,
        task_id=task_id,
        revision=revision
    )

    try:

        yield data

    finally:

        db.session.rollback()

        params = {"period_id": period_id}

        # Remove temporary records in FK-safe order.

        persistence.execute("""
            DELETE le
            FROM schedule_block_lock_events le
            JOIN approved_schedule_blocks ab
                ON ab.approved_block_id = le.approved_block_id
            JOIN approved_schedule_versions av
                ON av.version_id = ab.version_id
            WHERE av.period_id = :period_id
        """, params)

        persistence.execute("""
            DELETE ci
            FROM proposal_change_items ci
            JOIN schedule_proposals sp
                ON sp.proposal_id = ci.proposal_id
            WHERE sp.period_id = :period_id
        """, params)

        # Remove capacity accounting before calendar blocks.
        persistence.execute("""
            DELETE le
            FROM capacity_ledger_events le
            JOIN capacity_segments cs
                ON cs.capacity_segment_id = le.capacity_segment_id
            WHERE cs.period_id = :period_id
        """, {
            "period_id": period_id
        })

        persistence.execute("""
            DELETE FROM capacity_segments
            WHERE period_id = :period_id
        """, {
            "period_id": period_id
        })

        persistence.execute("""
            DELETE ab
            FROM approved_schedule_blocks ab
            JOIN approved_schedule_versions av
                ON av.version_id = ab.version_id
            WHERE av.period_id = :period_id
        """, params)

        persistence.execute("""
            DELETE FROM approved_schedule_versions
            WHERE period_id = :period_id
        """, params)

        persistence.execute("""
            DELETE FROM deadline_risk_evaluations
            WHERE period_id = :period_id
        """, params)

        persistence.execute("""
            DELETE FROM schedule_proposals
            WHERE period_id = :period_id
        """, params)

        db.session.commit()


# ========================================
# TEST HELPER
# ========================================

def save(environment):

    return persistence.generate_and_save_proposal(
        environment.user_id,
        environment.period_id
    )


def get_proposal(environment, proposal_id):

    return persistence.get_saved_proposal(
        environment.user_id,
        proposal_id
    )


# ========================================
# PROPOSAL PERSISTENCE
# ========================================

def test_save_proposal(environment):

    proposal_id = save(environment)

    proposal = get_proposal(
        environment,
        proposal_id
    )

    assert proposal["proposal_status"] == "READY"

    assert not proposal["is_stale"]

    assert proposal["source_input_revision"] == (
        environment.revision
    )


def test_proposal_blocks_saved(environment):

    proposal = get_proposal(
        environment,
        save(environment)
    )

    kinds = {
        block["block_kind"]
        for block in proposal["blocks"]
    }

    assert kinds == {"STUDY", "RESERVE"}

    assert len(proposal["blocks"]) == 2


def test_unplaced_workload_saved(environment):

    proposal = get_proposal(
        environment,
        save(environment)
    )

    unplaced = proposal["unplaced_tasks"]

    assert len(unplaced) == 1

    assert unplaced[0]["unplaced_minutes"] == 35

    assert unplaced[0]["reason_code"] == (
        "SEARCH_UNRESOLVED"
    )


def test_deadline_risk_saved(environment):

    save(environment)

    risk = persistence.execute("""
        SELECT *
        FROM deadline_risk_evaluations
        WHERE period_id = :period_id
    """, {
        "period_id": environment.period_id
    }).mappings().one()

    assert risk["risk_state"] == "UNRESOLVED_SEARCH"

    assert risk["reason_code"] == "HEURISTIC_SEARCH"

    assert risk["remaining_minutes"] == 60


def test_replacement_invalidates_old_proposal(environment):

    first_id = save(environment)

    second_id = save(environment)

    first = get_proposal(environment, first_id)

    second = get_proposal(environment, second_id)

    assert first["proposal_status"] == "STALE"

    assert second["proposal_status"] == "READY"


# ========================================
# APPROVAL AND VERSION MANAGEMENT
# ========================================

def test_approve_proposal(environment):

    proposal_id = save(environment)

    version_id = approval.approve_schedule_proposal(
        environment.user_id,
        proposal_id
    )

    schedule = approval.get_approved_schedule(
        environment.user_id,
        environment.period_id
    )

    assert schedule["version_id"] == version_id

    assert schedule["version_number"] == 1

    assert not schedule["needs_recovery"]

    assert get_proposal(
        environment,
        proposal_id
    )["proposal_status"] == "APPROVED"


def test_approved_blocks_match_proposal(environment):

    proposal_id = save(environment)

    approval.approve_schedule_proposal(
        environment.user_id,
        proposal_id
    )

    proposal = get_proposal(
        environment,
        proposal_id
    )

    schedule = approval.get_approved_schedule(
        environment.user_id,
        environment.period_id
    )

    fields = (
        "task_id",
        "block_kind",
        "original_capacity_kind",
        "start_at_utc",
        "end_at_utc"
    )

    expected = [
        tuple(block[field] for field in fields)
        for block in proposal["blocks"]
    ]

    actual = [
        tuple(block[field] for field in fields)
        for block in schedule["blocks"]
    ]

    assert actual == expected


def test_version_history(environment):

    proposal_id = save(environment)

    approval.approve_schedule_proposal(
        environment.user_id,
        proposal_id
    )

    history = approval.get_schedule_version_history(
        environment.user_id,
        environment.period_id
    )

    assert len(history) == 1

    assert history[0]["version_number"] == 1


def test_duplicate_approval_rejected(environment):

    proposal_id = save(environment)

    approval.approve_schedule_proposal(
        environment.user_id,
        proposal_id
    )

    with pytest.raises(ValueError):

        approval.approve_schedule_proposal(
            environment.user_id,
            proposal_id
        )


def test_initial_generation_after_approval_rejected(
    environment
):

    proposal_id = save(environment)

    approval.approve_schedule_proposal(
        environment.user_id,
        proposal_id
    )

    with pytest.raises(ValueError):

        save(environment)


# ========================================
# REJECTION AND STALE PROPOSALS
# ========================================

def test_reject_proposal(environment):

    proposal_id = save(environment)

    approval.reject_schedule_proposal(
        environment.user_id,
        proposal_id
    )

    assert get_proposal(
        environment,
        proposal_id
    )["proposal_status"] == "REJECTED"


def test_rejected_proposal_cannot_be_approved(environment):

    proposal_id = save(environment)

    approval.reject_schedule_proposal(
        environment.user_id,
        proposal_id
    )

    with pytest.raises(ValueError):

        approval.approve_schedule_proposal(
            environment.user_id,
            proposal_id
        )


def test_stale_revision_rejected(environment):

    proposal_id = save(environment)

    persistence.execute("""
        UPDATE planning_periods
        SET input_revision = input_revision + 1
        WHERE period_id = :period_id
    """, {
        "period_id": environment.period_id
    })

    db.session.commit()

    assert get_proposal(
        environment,
        proposal_id
    )["is_stale"]

    with pytest.raises(ValueError, match="outdated"):

        approval.approve_schedule_proposal(
            environment.user_id,
            proposal_id
        )


def test_approved_schedule_needs_recovery(environment):

    proposal_id = save(environment)

    approval.approve_schedule_proposal(
        environment.user_id,
        proposal_id
    )

    persistence.execute("""
        UPDATE planning_periods
        SET input_revision = input_revision + 1
        WHERE period_id = :period_id
    """, {
        "period_id": environment.period_id
    })

    db.session.commit()

    schedule = approval.get_approved_schedule(
        environment.user_id,
        environment.period_id
    )

    assert schedule["needs_recovery"]


# ========================================
# OWNERSHIP AND SECURITY
# ========================================

def test_other_student_cannot_view_proposal(environment):

    proposal_id = save(environment)

    assert persistence.get_saved_proposal(
        environment.foreign_user_id,
        proposal_id
    ) is None


def test_other_student_cannot_approve(environment):

    proposal_id = save(environment)

    with pytest.raises(ValueError):

        approval.approve_schedule_proposal(
            environment.foreign_user_id,
            proposal_id
        )


def test_other_student_cannot_reject(environment):

    proposal_id = save(environment)

    with pytest.raises(ValueError):

        approval.reject_schedule_proposal(
            environment.foreign_user_id,
            proposal_id
        )


def test_other_student_cannot_generate(environment):

    with pytest.raises(ValueError):

        persistence.generate_and_save_proposal(
            environment.foreign_user_id,
            environment.period_id
        )


def test_other_student_cannot_view_approved_schedule(
    environment
):

    proposal_id = save(environment)

    approval.approve_schedule_proposal(
        environment.user_id,
        proposal_id
    )

    assert approval.get_approved_schedule(
        environment.foreign_user_id,
        environment.period_id
    ) is None


# ========================================
# SCHEDULE CONSTRAINT PROTECTION
# ========================================

def test_expired_proposal_rejected(
    environment,
    monkeypatch
):

    proposal_id = save(environment)

    future = persistence.utc_now() + timedelta(days=30)

    monkeypatch.setattr(
        approval,
        "utc_now",
        lambda: future
    )

    with pytest.raises(ValueError, match="expired"):

        approval.approve_schedule_proposal(
            environment.user_id,
            proposal_id
        )


def test_overlapping_blocks_rejected(environment):

    proposal_id = save(environment)

    persistence.execute("""
        INSERT INTO proposal_blocks (
            proposal_id,
            task_id,
            block_kind,
            original_capacity_kind,
            start_at_utc,
            end_at_utc
        )
        SELECT
            proposal_id,
            task_id,
            block_kind,
            original_capacity_kind,
            start_at_utc,
            end_at_utc
        FROM proposal_blocks
        WHERE proposal_id = :proposal_id
          AND block_kind = 'STUDY'
    """, {
        "proposal_id": proposal_id
    })

    db.session.commit()

    with pytest.raises(ValueError, match="Overlapping"):

        approval.approve_schedule_proposal(
            environment.user_id,
            proposal_id
        )


def test_empty_study_proposal_rejected(environment):

    proposal_id = save(environment)

    persistence.execute("""
        DELETE FROM proposal_blocks
        WHERE proposal_id = :proposal_id
          AND block_kind = 'STUDY'
    """, {
        "proposal_id": proposal_id
    })

    db.session.commit()

    with pytest.raises(ValueError, match="no study"):

        approval.approve_schedule_proposal(
            environment.user_id,
            proposal_id
        )


# ========================================
# TRANSACTION ROLLBACK
# ========================================

def test_persistence_failure_rolls_back(
    environment,
    monkeypatch
):

    original = persistence.save_proposal_block

    def simulated_failure(*args, **kwargs):

        original(*args, **kwargs)

        raise RuntimeError(
            "Simulated persistence failure."
        )

    monkeypatch.setattr(
        persistence,
        "save_proposal_block",
        simulated_failure
    )

    with pytest.raises(RuntimeError):

        save(environment)

    count = persistence.execute("""
        SELECT COUNT(*)
        FROM schedule_proposals
        WHERE period_id = :period_id
    """, {
        "period_id": environment.period_id
    }).scalar()

    assert count == 0


def test_approval_failure_rolls_back(
    environment,
    monkeypatch
):

    proposal_id = save(environment)

    original = approval.execute

    def simulated_failure(sql, parameters=None):

        if "INSERT INTO approved_schedule_blocks" in sql:

            raise RuntimeError(
                "Simulated approval failure."
            )

        return original(sql, parameters)

    monkeypatch.setattr(
        approval,
        "execute",
        simulated_failure
    )

    with pytest.raises(RuntimeError):

        approval.approve_schedule_proposal(
            environment.user_id,
            proposal_id
        )

    assert approval.get_approved_schedule(
        environment.user_id,
        environment.period_id
    ) is None

    assert get_proposal(
        environment,
        proposal_id
    )["proposal_status"] == "READY"

