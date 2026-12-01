
from datetime import date

import pytest

from app.services.capacity_service import (
    build_capacity_summary
)


@pytest.fixture(autouse=True)
def configure_planning_route_tests(
    request,
    monkeypatch
):

    # Apply these mocks only to planning route tests.

    if (
        request.module.__name__.split(".")[-1]
        != "test_planning_routes"
    ):

        return

    # Provide a predictable student local date.

    monkeypatch.setattr(
        "app.routes.planning.get_student_today",
        lambda user_id: date(2026, 11, 25)
    )

    # Provide an empty capacity summary for
    # mocked planning periods.

    def mock_planning_capacity(
        user_id,
        period_id,
        remaining_only=True,
        now=None
    ):

        capacity = build_capacity_summary(
            intervals=[],
            allocation_percent=80,
            remaining_only=remaining_only,
            now=now
        )

        capacity["availability_configured"] = False

        return capacity

    monkeypatch.setattr(
        "app.routes.planning.get_planning_capacity",
        mock_planning_capacity
    )
