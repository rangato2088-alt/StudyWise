
from datetime import datetime, timedelta, timezone
import random

import pytest

from app.algorithms.interval_avl_tree import (
    IntervalAVLTree
)


NOW = datetime(2026, 12, 1, 8, 0)


def time(minutes):

    return NOW + timedelta(minutes=minutes)


def add(tree, interval_id, start, end, **kwargs):

    return tree.insert(
        interval_id,
        time(start),
        time(end),
        **kwargs
    )


def test_empty_tree():

    tree = IntervalAVLTree()

    assert len(tree) == 0
    assert tree.is_valid()
    assert not tree.has_overlap(time(0), time(60))


def test_insert_interval():

    tree = IntervalAVLTree()

    add(tree, 1, 0, 60)

    assert len(tree) == 1
    assert tree.get(1).end == time(60)
    assert tree.is_valid()


@pytest.mark.parametrize(
    "starts",
    [
        [60, 30, 0],
        [0, 30, 60],
        [60, 0, 30],
        [0, 60, 30]
    ]
)
def test_avl_rotations(starts):

    tree = IntervalAVLTree()

    for index, start in enumerate(starts, 1):

        add(tree, index, start, start + 20)

    assert tree.root.interval.start == time(30)

    assert tree.is_valid()


def test_duplicate_id():

    tree = IntervalAVLTree()

    add(tree, 1, 0, 30)

    with pytest.raises(ValueError):

        add(tree, 1, 60, 90)


@pytest.mark.parametrize(
    "start, end",
    [
        (10, 20),
        (-10, 10),
        (20, 40),
        (-10, 40),
        (0, 30)
    ]
)
def test_overlap_detection(start, end):

    tree = IntervalAVLTree()

    add(tree, 1, 0, 30)

    assert tree.has_overlap(
        time(start), time(end)
    )


def test_adjacent_intervals_allowed():

    tree = IntervalAVLTree()

    add(tree, 1, 0, 30)
    add(tree, 2, 30, 60)

    assert len(tree) == 2
    assert tree.is_valid()


def test_reject_conflicting_insert():

    tree = IntervalAVLTree()

    add(tree, 1, 0, 60)

    with pytest.raises(ValueError, match="overlaps"):

        add(tree, 2, 30, 90)

    assert len(tree) == 1


def test_find_multiple_overlaps():

    tree = IntervalAVLTree()

    add(tree, 1, 0, 30)
    add(tree, 2, 40, 60)
    add(tree, 3, 70, 90)

    matches = tree.find_overlaps(
        time(20), time(80)
    )

    assert [
        item.interval_id for item in matches
    ] == [1, 2, 3]


def test_augmented_max_end():

    tree = IntervalAVLTree()

    add(tree, 1, 0, 200)

    add(
        tree, 2, 30, 60,
        reject_overlap=False
    )

    add(
        tree, 3, 90, 120,
        reject_overlap=False
    )

    assert tree.root.max_end == time(200)

    assert tree.has_overlap(
        time(150), time(180)
    )

    assert tree.is_valid()


def test_remove_interval():

    tree = IntervalAVLTree()

    add(tree, 1, 0, 60)

    assert tree.remove(1)

    assert not tree.has_overlap(
        time(0), time(60)
    )

    assert tree.is_valid()


def test_remove_root_with_children():

    tree = IntervalAVLTree()

    add(tree, 1, 30, 50)
    add(tree, 2, 0, 20)
    add(tree, 3, 60, 80)

    assert tree.remove(1)
    assert tree.is_valid()

    assert [
        item.interval_id
        for item in tree.inorder()
    ] == [2, 3]


def test_remove_missing_interval():

    tree = IntervalAVLTree()

    assert not tree.remove(99)


def test_locked_interval_protection():

    tree = IntervalAVLTree()

    add(tree, 1, 0, 60, locked=True)

    with pytest.raises(ValueError, match="Locked"):

        tree.remove(1)

    assert len(tree) == 1


def test_free_intervals():

    tree = IntervalAVLTree()

    add(tree, 1, 20, 40)
    add(tree, 2, 60, 80)

    assert tree.free_intervals(
        time(0), time(100)
    ) == [

        (time(0), time(20)),

        (time(40), time(60)),

        (time(80), time(100))

    ]


def test_free_intervals_with_overlapping_busy_time():

    tree = IntervalAVLTree()

    add(tree, 1, 0, 50)

    add(
        tree, 2, 30, 80,
        reject_overlap=False
    )

    assert tree.free_intervals(
        time(0), time(100)
    ) == [(time(80), time(100))]


def test_fully_occupied_window():

    tree = IntervalAVLTree()

    add(tree, 1, 0, 100)

    assert tree.free_intervals(
        time(20), time(80)
    ) == []


@pytest.mark.parametrize(
    "start, end",
    [(30, 10), (30, 30)]
)
def test_invalid_range(start, end):

    tree = IntervalAVLTree()

    with pytest.raises(ValueError):

        add(tree, 1, start, end)


@pytest.mark.parametrize(
    "interval_id",
    [0, -1, True, "1"]
)
def test_invalid_id(interval_id):

    tree = IntervalAVLTree()

    with pytest.raises(ValueError):

        add(tree, interval_id, 0, 30)


def test_timezone_normalization():

    tree = IntervalAVLTree()

    tree.insert(
        1,
        time(0).replace(tzinfo=timezone.utc),
        time(30).replace(tzinfo=timezone.utc)
    )

    assert tree.get(1).start == NOW


def test_large_tree():

    tree = IntervalAVLTree()

    for index in range(1000):

        add(
            tree,
            index + 1,
            index * 30,
            index * 30 + 20
        )

    assert len(tree) == 1000
    assert tree.is_valid()
    assert tree.root.height <= 15


def test_random_removals():

    rng = random.Random(42)

    tree = IntervalAVLTree()

    for index in range(500):

        add(
            tree,
            index + 1,
            index * 30,
            index * 30 + 20
        )

    ids = list(range(1, 501))

    rng.shuffle(ids)

    for interval_id in ids:

        assert tree.remove(interval_id)
        assert tree.is_valid()

    assert len(tree) == 0


def test_overlap_search_against_brute_force():

    rng = random.Random(42)

    tree = IntervalAVLTree()

    for index in range(300):

        start = rng.randint(0, 1000)

        add(
            tree,
            index + 1,
            start,
            start + rng.randint(1, 100),
            reject_overlap=False
        )

    for _ in range(100):

        start = time(rng.randint(0, 1000))

        end = start + timedelta(minutes=50)

        expected = [
            item.interval_id
            for item in tree.inorder()
            if item.start < end and start < item.end
        ]

        actual = [
            item.interval_id
            for item in tree.find_overlaps(start, end)
        ]

        assert actual == expected

        assert tree.has_overlap(
            start, end
        ) == bool(expected)

    assert tree.is_valid()
