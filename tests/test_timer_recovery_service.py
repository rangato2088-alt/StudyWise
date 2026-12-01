
import pytest

from test_study_progress_service import (
    app,
    students,
    tasks,
    timer_environment,
    environment,
    task_details,
    confirm
)

from test_study_timer_service import (
    start,
    advance,
    apply
)

from app.services.study_progress_service import (
    get_progress_review
)


def abandoned_session(env):

    session_id = start(env)

    advance(env, 480)

    apply(
        env,
        session_id,
        "STOP"
    )

    return session_id


def test_recovery_warning_available(environment):

    session_id = abandoned_session(environment)

    review = get_progress_review(
        environment["user_id"],
        session_id
    )

    assert review["recovery"].requires_review


@pytest.mark.parametrize(
    "outcome, remaining",
    [
        ("COMPLETED", None),
        ("PARTIAL", 15),
        ("NOT_COMPLETED", None)
    ]
)
def test_verified_progress_blocked(
    environment,
    outcome,
    remaining
):

    before = task_details(environment)

    session_id = abandoned_session(environment)

    with pytest.raises(
        ValueError,
        match="unusually long"
    ):

        confirm(
            environment,
            session_id,
            outcome,
            remaining=remaining
        )

    assert task_details(environment) == before


def test_uncertain_session_can_be_saved(environment):

    before = task_details(environment)

    session_id = abandoned_session(environment)

    result = confirm(
        environment,
        session_id,
        "UNKNOWN"
    )

    assert result["verification_state"] == "UNCERTAIN"

    assert not result["progress_changed"]

    assert task_details(environment) == before


def test_normal_session_still_supported(environment):

    session_id = start(environment)

    advance(environment, 25)

    apply(
        environment,
        session_id,
        "STOP"
    )

    result = confirm(
        environment,
        session_id,
        "PARTIAL",
        remaining=15
    )

    assert result["verification_state"] == "VERIFIED"

    assert result["remaining_focus_minutes"] == 15
