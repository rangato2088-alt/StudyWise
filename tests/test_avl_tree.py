
from datetime import datetime, timedelta, timezone
import random

import pytest

from app.algorithms.avl_tree import AVLTree


BASE = datetime(2026, 12, 1)


def deadline(day):

    return BASE + timedelta(days=day)


# EMPTY TREE

def test_empty_tree():

    tree = AVLTree()

    assert len(tree) == 0
    assert tree.inorder() == []
    assert tree.earliest_deadline() is None
    assert tree.is_valid()


# INSERTION AND ROTATIONS

@pytest.mark.parametrize(
    "days",
    [
        [3, 2, 1],
        [1, 2, 3],
        [3, 1, 2],
        [1, 3, 2]
    ]
)
def test_all_four_rotations(days):

    tree = AVLTree()

    for day in days:

        tree.insert(deadline(day), day)

    assert tree.root.key[0] == deadline(2)

    assert tree.is_valid()

    assert len(tree) == 3


def test_insert_and_search():

    tree = AVLTree()

    assert tree.insert(deadline(1), 10)

    assert tree.search(deadline(1), 10)

    assert not tree.search(deadline(2), 10)


def test_duplicate_entry():

    tree = AVLTree()

    assert tree.insert(deadline(1), 10)

    assert not tree.insert(deadline(1), 10)

    assert len(tree) == 1


def test_same_deadline_different_tasks():

    tree = AVLTree()

    tree.insert(deadline(1), 10)
    tree.insert(deadline(1), 20)

    assert len(tree) == 2

    assert tree.search(deadline(1), 10)
    assert tree.search(deadline(1), 20)

    assert tree.is_valid()


# SORTED DEADLINES

def test_inorder_traversal():

    tree = AVLTree()

    for day in [5, 2, 8, 1, 3]:

        tree.insert(deadline(day), day)

    assert tree.inorder() == [
        (deadline(day), day)
        for day in [1, 2, 3, 5, 8]
    ]


def test_earliest_deadline():

    tree = AVLTree()

    for day in [5, 3, 8, 1]:

        tree.insert(deadline(day), day)

    assert tree.earliest_deadline() == (
        deadline(1), 1
    )


# DELETION

@pytest.mark.parametrize(
    "removed",
    [1, 6, 4]
)
def test_delete_leaf_one_child_and_two_children(
    removed
):

    tree = AVLTree()

    for day in [4, 2, 6, 1, 3, 5]:

        tree.insert(deadline(day), day)

    assert tree.delete(
        deadline(removed),
        removed
    )

    assert not tree.search(
        deadline(removed),
        removed
    )

    assert len(tree) == 5

    assert tree.is_valid()


def test_delete_missing_entry():

    tree = AVLTree()

    tree.insert(deadline(1), 1)

    assert not tree.delete(deadline(2), 2)

    assert len(tree) == 1

    assert tree.is_valid()


def test_delete_all_entries():

    tree = AVLTree()

    for day in range(20):

        tree.insert(deadline(day), day + 1)

    for day in range(20):

        assert tree.delete(
            deadline(day),
            day + 1
        )

        assert tree.is_valid()

    assert len(tree) == 0
    assert tree.root is None


# DEADLINE UPDATE

def test_update_deadline():

    tree = AVLTree()

    tree.insert(deadline(1), 10)

    assert tree.update_deadline(
        10,
        deadline(1),
        deadline(5)
    )

    assert not tree.search(deadline(1), 10)

    assert tree.search(deadline(5), 10)

    assert len(tree) == 1

    assert tree.is_valid()


def test_update_missing_deadline():

    tree = AVLTree()

    assert not tree.update_deadline(
        10,
        deadline(1),
        deadline(5)
    )

    assert len(tree) == 0


# RANGE AND OVERDUE SEARCH

def test_range_search():

    tree = AVLTree()

    for day in range(1, 11):

        tree.insert(deadline(day), day)

    assert tree.range_search(
        deadline(3),
        deadline(6)
    ) == [
        (deadline(day), day)
        for day in range(3, 7)
    ]


def test_range_includes_duplicate_deadlines():

    tree = AVLTree()

    for task_id in range(1, 11):

        tree.insert(deadline(1), task_id)

    assert len(
        tree.range_search(
            deadline(1),
            deadline(1)
        )
    ) == 10


def test_invalid_range():

    tree = AVLTree()

    with pytest.raises(ValueError):

        tree.range_search(
            deadline(5),
            deadline(1)
        )


def test_overdue_tasks():

    tree = AVLTree()

    for day in range(1, 6):

        tree.insert(deadline(day), day)

    assert tree.overdue_tasks(
        deadline(3)
    ) == [
        (deadline(1), 1),
        (deadline(2), 2)
    ]


# INPUT VALIDATION

@pytest.mark.parametrize(
    "task_id",
    [0, -1, True, "1"]
)
def test_invalid_task_id(task_id):

    tree = AVLTree()

    with pytest.raises(ValueError):

        tree.insert(deadline(1), task_id)


def test_invalid_deadline():

    tree = AVLTree()

    with pytest.raises(ValueError):

        tree.insert(None, 1)


def test_utc_normalization():

    tree = AVLTree()

    aware = deadline(1).replace(
        tzinfo=timezone.utc
    )

    tree.insert(aware, 1)

    assert tree.search(deadline(1), 1)


# LARGE DATASETS

def test_sorted_insertion_1000_tasks():

    tree = AVLTree()

    for i in range(1000):

        tree.insert(
            BASE + timedelta(minutes=i),
            i + 1
        )

    assert len(tree) == 1000

    assert tree.is_valid()

    assert tree.root.height <= 15


def test_random_insertions_and_deletions():

    rng = random.Random(42)

    tree = AVLTree()

    numbers = list(range(500))

    rng.shuffle(numbers)

    expected = set()

    for i in numbers:

        key = (
            BASE + timedelta(minutes=i),
            i + 1
        )

        tree.insert(*key)

        expected.add(key)

    assert tree.inorder() == sorted(expected)

    assert tree.is_valid()

    rng.shuffle(numbers)

    for i in numbers[:250]:

        key = (
            BASE + timedelta(minutes=i),
            i + 1
        )

        tree.delete(*key)

        expected.remove(key)

        assert tree.is_valid()

    assert len(tree) == 250

    assert tree.inorder() == sorted(expected)
