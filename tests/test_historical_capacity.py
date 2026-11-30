
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import app.routes.planning as planning_routes


@pytest.fixture
def period():

    return SimpleNamespace(
        period_id=1,
        user_id=123,
        period_status="CLOSED",
        allocation_percent=80
    )


@pytest.fixture
def services(monkeypatch):

    occurrences = Mock(return_value=[
        SimpleNamespace(
            start_at_utc=datetime(
                2026, 12, 7, 2, 30
            ),
            end_at_utc=datetime(
                2026, 12, 7, 6, 30
            )
        ),
        SimpleNamespace(
            start_at_utc=datetime(
                2026, 12, 14, 2, 30
            ),
            end_at_utc=datetime(
                2026, 12, 14, 6, 30
            )
        )
    ])

    current_capacity = Mock(
        return_value={"total_minutes": 120}
    )

    monkeypatch.setattr(
        planning_routes,
        "get_availability_occurrences",
        occurrences
    )

    monkeypatch.setattr(
        planning_routes,
        "get_planning_capacity",
        current_capacity
    )

    return SimpleNamespace(
        occurrences=occurrences,
        current_capacity=current_capacity
    )


# ========================================
# HISTORICAL CAPACITY TESTS
# ========================================

def test_closed_period_total_capacity(
    period,
    services
):

    result = planning_routes.get_overview_capacity(
        123,
        period
    )

    assert result["total_minutes"] == 480

    assert result["total_display"] == "8h 00m"


def test_closed_period_normal_capacity(
    period,
    services
):

    result = planning_routes.get_overview_capacity(
        123,
        period
    )

    assert result["normal_display"] == "6h 24m"


def test_closed_period_reserve_capacity(
    period,
    services
):

    result = planning_routes.get_overview_capacity(
        123,
        period
    )

    assert result["reserve_display"] == "1h 36m"


def test_closed_period_uses_stored_occurrences(
    period,
    services
):

    planning_routes.get_overview_capacity(
        123,
        period
    )

    services.occurrences.assert_called_once_with(
        123,
        1
    )

    services.current_capacity.assert_not_called()


def test_closed_period_availability_configured(
    period,
    services
):

    result = planning_routes.get_overview_capacity(
        123,
        period
    )

    assert result["availability_configured"] is True


def test_closed_period_without_availability(
    period,
    services
):

    services.occurrences.return_value = []

    result = planning_routes.get_overview_capacity(
        123,
        period
    )

    assert result["total_minutes"] == 0

    assert result["availability_configured"] is False


def test_historical_overlapping_occurrences(
    period,
    services
):

    services.occurrences.return_value = [

        SimpleNamespace(
            start_at_utc=datetime(
                2026, 12, 7, 8, 0
            ),
            end_at_utc=datetime(
                2026, 12, 7, 12, 0
            )
        ),

        SimpleNamespace(
            start_at_utc=datetime(
                2026, 12, 7, 10, 0
            ),
            end_at_utc=datetime(
                2026, 12, 7, 14, 0
            )
        )

    ]

    result = planning_routes.get_overview_capacity(
        123,
        period
    )

    assert result["total_minutes"] == 360

    assert result["total_display"] == "6h 00m"


# ========================================
# DRAFT AND ACTIVE PERIOD TESTS
# ========================================

@pytest.mark.parametrize(
    "status",
    ["DRAFT", "ACTIVE"]
)
def test_current_period_remaining_capacity(
    period,
    services,
    status
):

    period.period_status = status

    result = planning_routes.get_overview_capacity(
        123,
        period
    )

    assert result["total_minutes"] == 120

    services.current_capacity.assert_called_once_with(
        123,
        1,
        remaining_only=True
    )

    services.occurrences.assert_not_called()


# ========================================
# HISTORICAL ALLOCATION TESTS
# ========================================

@pytest.mark.parametrize(
    "percentage, normal, reserve",
    [
        (70, 336, 144),
        (80, 384, 96),
        (90, 432, 48),
        (100, 480, 0)
    ]
)
def test_historical_allocation_percentages(
    period,
    services,
    percentage,
    normal,
    reserve
):

    period.allocation_percent = percentage

    result = planning_routes.get_overview_capacity(
        123,
        period
    )

    assert result["normal_minutes"] == normal

    assert result["reserve_minutes"] == reserve

    assert result["total_minutes"] == 480
