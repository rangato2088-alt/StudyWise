
import random

import pytest

from app.algorithms.max_heap import MaxHeap


# ========================================
# EMPTY HEAP
# ========================================

def test_empty_heap():

    heap = MaxHeap()

    assert heap.is_empty()
    assert len(heap) == 0
    assert heap.peek() is None
    assert heap.extract_max() is None
    assert heap.is_valid()


# ========================================
# INSERTION AND EXTRACTION
# ========================================

def test_insert_task():

    heap = MaxHeap()

    heap.insert(1, 85)

    assert len(heap) == 1
    assert heap.peek().task_id == 1
    assert heap.peek().priority == 85


def test_highest_priority_at_root():

    heap = MaxHeap()

    heap.insert(1, 30)
    heap.insert(2, 95)
    heap.insert(3, 70)

    assert heap.peek().task_id == 2
    assert heap.is_valid()


def test_peek_does_not_remove():

    heap = MaxHeap([(1, 90), (2, 80)])

    assert heap.peek().task_id == 1
    assert len(heap) == 2


def test_extract_max():

    heap = MaxHeap([
        (1, 50),
        (2, 90),
        (3, 70)
    ])

    assert heap.extract_max().task_id == 2

    assert heap.peek().task_id == 3

    assert len(heap) == 2
    assert heap.is_valid()


def test_extract_all_in_priority_order():

    heap = MaxHeap([
        (1, 30),
        (2, 90),
        (3, 50),
        (4, 100)
    ])

    results = []

    while not heap.is_empty():

        results.append(
            heap.extract_max().priority
        )

        assert heap.is_valid()

    assert results == [100, 90, 50, 30]


def test_equal_priorities():

    heap = MaxHeap([
        (5, 80),
        (2, 80),
        (3, 80)
    ])

    assert heap.extract_max().task_id == 2
    assert heap.extract_max().task_id == 3
    assert heap.extract_max().task_id == 5


def test_duplicate_task_rejected():

    heap = MaxHeap()

    heap.insert(1, 50)

    with pytest.raises(ValueError):

        heap.insert(1, 90)

    assert len(heap) == 1
    assert heap.is_valid()


# ========================================
# SEARCH AND RETRIEVAL
# ========================================

def test_get_existing_task():

    heap = MaxHeap([(1, 75)])

    assert heap.get(1).priority == 75


def test_get_missing_task():

    heap = MaxHeap()

    assert heap.get(99) is None


def test_contains():

    heap = MaxHeap([(1, 75)])

    assert heap.contains(1)
    assert not heap.contains(2)


# ========================================
# PRIORITY UPDATES
# ========================================

def test_increase_priority():

    heap = MaxHeap([
        (1, 80),
        (2, 40)
    ])

    heap.update_priority(2, 95)

    assert heap.peek().task_id == 2
    assert heap.is_valid()


def test_decrease_priority():

    heap = MaxHeap([
        (1, 95),
        (2, 80)
    ])

    heap.update_priority(1, 20)

    assert heap.peek().task_id == 2
    assert heap.is_valid()


def test_unchanged_priority():

    heap = MaxHeap([(1, 80)])

    heap.update_priority(1, 80)

    assert heap.peek().priority == 80
    assert len(heap) == 1
    assert heap.is_valid()


def test_update_missing_task():

    heap = MaxHeap()

    with pytest.raises(ValueError):

        heap.update_priority(99, 80)


# ========================================
# REMOVE SPECIFIC TASKS
# ========================================

def test_remove_root():

    heap = MaxHeap([
        (1, 100),
        (2, 90),
        (3, 50)
    ])

    heap.remove(1)

    assert heap.peek().task_id == 2
    assert not heap.contains(1)
    assert heap.is_valid()


def test_remove_non_root():

    heap = MaxHeap([
        (1, 100),
        (2, 90),
        (3, 80),
        (4, 70)
    ])

    heap.remove(2)

    assert len(heap) == 3
    assert not heap.contains(2)
    assert heap.is_valid()


def test_remove_only_task():

    heap = MaxHeap([(1, 100)])

    heap.remove(1)

    assert heap.is_empty()
    assert heap.is_valid()


def test_remove_missing_task():

    heap = MaxHeap([(1, 100)])

    assert heap.remove(99) is None
    assert len(heap) == 1


# ========================================
# BUILD HEAP
# ========================================

def test_build_heap():

    heap = MaxHeap([
        (1, 20),
        (2, 50),
        (3, 100),
        (4, 70)
    ])

    assert heap.peek().task_id == 3
    assert heap.is_valid()


def test_build_heap_duplicate_rejected():

    with pytest.raises(ValueError):

        MaxHeap([
            (1, 30),
            (1, 90)
        ])


def test_failed_rebuild_preserves_heap():

    heap = MaxHeap([(1, 80)])

    with pytest.raises(ValueError):

        heap.build_heap([
            (2, 70),
            (2, 90)
        ])

    assert len(heap) == 1
    assert heap.peek().task_id == 1
    assert heap.is_valid()


# ========================================
# NON-DESTRUCTIVE SORTING
# ========================================

def test_priority_order():

    heap = MaxHeap([
        (1, 30),
        (2, 90),
        (3, 60)
    ])

    results = heap.priority_order()

    assert [
        item.priority for item in results
    ] == [90, 60, 30]

    assert len(heap) == 3
    assert heap.is_valid()


def test_clear_heap():

    heap = MaxHeap([
        (1, 70),
        (2, 80)
    ])

    heap.clear()

    assert heap.is_empty()
    assert heap.is_valid()


# ========================================
# INVALID INPUT VALIDATION
# ========================================

@pytest.mark.parametrize(
    "task_id",
    [0, -1, True, "1"]
)
def test_invalid_task_id(task_id):

    heap = MaxHeap()

    with pytest.raises(ValueError):

        heap.insert(task_id, 80)


@pytest.mark.parametrize(
    "priority",
    [
        -1,
        101,
        True,
        "90",
        None,
        float("nan"),
        float("inf"),
        float("-inf")
    ]
)
def test_invalid_priority(priority):

    heap = MaxHeap()

    with pytest.raises(ValueError):

        heap.insert(1, priority)


def test_priority_boundaries():

    heap = MaxHeap([
        (1, 0),
        (2, 100)
    ])

    assert heap.peek().priority == 100
    assert heap.get(1).priority == 0
    assert heap.is_valid()


# ========================================
# LARGE DATASETS
# ========================================

def test_1000_tasks():

    rng = random.Random(42)

    entries = [
        (task_id, rng.randint(0, 100))

        for task_id in range(1, 1001)
    ]

    heap = MaxHeap(entries)

    assert len(heap) == 1000
    assert heap.is_valid()

    expected = sorted(
        entries,
        key=lambda item: (-item[1], item[0])
    )

    results = []

    while not heap.is_empty():

        item = heap.extract_max()

        results.append(
            (item.task_id, item.priority)
        )

    assert results == expected
    assert heap.is_valid()


def test_random_updates_and_removals():

    rng = random.Random(42)

    heap = MaxHeap()

    expected = {}

    for task_id in range(1, 501):

        priority = rng.randint(0, 100)

        heap.insert(task_id, priority)

        expected[task_id] = priority

    for _ in range(200):

        task_id = rng.choice(list(expected))

        priority = rng.randint(0, 100)

        heap.update_priority(
            task_id,
            priority
        )

        expected[task_id] = priority

        assert heap.is_valid()

    for _ in range(100):

        task_id = rng.choice(list(expected))

        heap.remove(task_id)

        del expected[task_id]

        assert heap.is_valid()

    ordered = sorted(
        expected.items(),
        key=lambda item: (-item[1], item[0])
    )

    assert [
        (entry.task_id, entry.priority)

        for entry in heap.priority_order()

    ] == ordered
