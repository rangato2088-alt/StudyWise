
from datetime import timedelta

import pytest

from test_continuous_scheduling_engine import (
    make_corrected_engine,
    NOW
)

from test_retained_session_reconciler import (
    item
)

from app.algorithms.repeated_recovery_engine import (
    RepeatedRecoveryEngine
)


def make_engine(
    minutes=100,
    retained=(),
    split=True,
    deadline=None
):

    original = make_corrected_engine(

        [

            {

                "id": 1,

                "minutes": minutes,

                "split": split,

                "deadline": deadline

            }

        ],

        windows=[(0, 200)],

        allocation=70

    )

    recovery = RepeatedRecoveryEngine(

        foundation=original.foundation,

        capacity_provider=original.provider,

        retained_items=retained

    )

    return original, recovery


def reserve_booking(locked=False):

    return item(

        1,

        1,

        150,

        175,

        capacity="RESERVE",

        locked=locked

    )


def test_existing_reserve_booking_preserved():

    booking = reserve_booking()

    original, engine = make_engine(

        retained=[booking]

    )

    result = engine.generate()

    assert booking["block"] in result.schedule.blocks

    assert result.retained_reserve_minutes == 25


def test_locked_reserve_booking_preserved():

    booking = reserve_booking(locked=True)

    original, engine = make_engine(

        retained=[booking]

    )

    result = engine.generate()

    assert booking["block"] in result.schedule.blocks


def test_existing_reserve_not_allocated_twice():

    original, engine = make_engine(

        minutes=25,

        retained=[reserve_booking()]

    )

    result = engine.generate()

    assert result.schedule.total_focus_minutes == 25

    assert result.additional_reserve_minutes == 0

    assert result.unallocated_focus_minutes == 0


def test_normal_capacity_used_before_additional_reserve():

    original, engine = make_engine(

        minutes=75,

        retained=[reserve_booking()]

    )

    result = engine.generate()

    assert result.schedule.total_focus_minutes == 75

    assert result.additional_reserve_minutes == 0

    assert result.remaining_reserve_minutes == 35


def test_additional_reserve_used_when_needed():

    original, engine = make_engine(

        minutes=300,

        retained=[reserve_booking()]

    )

    result = engine.generate()

    assert result.additional_reserve_minutes > 0

    assert result.requires_rearrangement


def test_reserve_capacity_conservation():

    original, engine = make_engine(

        minutes=300,

        retained=[reserve_booking()]

    )

    result = engine.generate()

    assert (

        result.retained_reserve_minutes

        + result.additional_reserve_minutes

        + result.remaining_reserve_minutes

    ) == 60


def test_workload_conservation():

    original, engine = make_engine(

        minutes=300,

        retained=[reserve_booking()]

    )

    result = engine.generate()

    assert (

        result.schedule.total_focus_minutes

        + result.unallocated_focus_minutes

    ) == 300


def test_existing_reserve_provenance_preserved():

    booking = reserve_booking()

    original, engine = make_engine(

        retained=[booking]

    )

    result = engine.generate()

    assert (

        booking["block"],

        "RESERVE"

    ) in result.block_provenance


def test_invalid_reserve_provenance_rejected():

    booking = reserve_booking()

    booking["capacity_kind"] = "NORMAL"

    original, engine = make_engine(

        retained=[booking]

    )

    with pytest.raises(ValueError):

        engine.generate()


def test_no_overlap_after_repeated_recovery():

    original, engine = make_engine(

        minutes=300,

        retained=[reserve_booking()]

    )

    result = engine.generate()

    blocks = result.schedule.blocks

    for first, second in zip(

        blocks,

        blocks[1:]

    ):

        assert first.end <= second.start


def test_invalid_locked_reserve_rejected():

    original, engine = make_engine(

        minutes=15,

        retained=[reserve_booking(locked=True)]

    )

    with pytest.raises(ValueError):

        engine.generate()


def test_no_retained_bookings():

    original, engine = make_engine(

        minutes=60

    )

    result = engine.generate()

    assert result.retained_reserve_minutes == 0

    assert result.additional_reserve_minutes == 0

    assert result.schedule.total_focus_minutes == 60


def test_deadline_prevents_additional_reserve():

    original, engine = make_engine(

        minutes=300,

        deadline=NOW + timedelta(minutes=130)

    )

    result = engine.generate()

    assert result.additional_reserve_minutes == 0

    assert result.unallocated_focus_minutes > 0


def test_original_provider_unchanged():

    original, engine = make_engine(

        retained=[reserve_booking()]

    )

    normal = list(
        original.provider.normal_windows
    )

    reserve = list(
        original.provider.reserve_windows
    )

    engine.generate()

    assert original.provider.normal_windows == normal

    assert original.provider.reserve_windows == reserve


def test_repeatable_generation():

    original, engine = make_engine(

        retained=[reserve_booking()]

    )

    assert engine.generate() == engine.generate()


def test_second_recovery_preserves_first_result():

    original, engine = make_engine(

        minutes=145,

        retained=[reserve_booking()]

    )

    first = engine.generate()

    retained = [

        {

            "approved_block_id": index,

            "block": block,

            "capacity_kind": capacity,

            "is_locked": False,

            "has_activity": False

        }

        for index, (block, capacity)

        in enumerate(
            first.block_provenance,
            start=1
        )

    ]

    second_engine = RepeatedRecoveryEngine(

        foundation=original.foundation,

        capacity_provider=original.provider,

        retained_items=retained

    )

    second = second_engine.generate()

    assert second.schedule.blocks == first.schedule.blocks

    assert second.additional_reserve_minutes == 0

    assert (

        second.remaining_reserve_minutes

        == first.remaining_reserve_minutes

    )
