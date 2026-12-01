
import pytest

from app.algorithms.directed_graph import DirectedGraph


@pytest.fixture
def graph():

    graph = DirectedGraph()

    for task_id in range(1, 6):

        graph.add_task(task_id)

    return graph


# ========================================
# GRAPH NODES
# ========================================

def test_empty_graph():

    graph = DirectedGraph()

    assert len(graph) == 0
    assert graph.edge_count == 0
    assert graph.topological_sort() == []
    assert graph.is_valid()


def test_add_task():

    graph = DirectedGraph()

    assert graph.add_task(1)
    assert graph.contains(1)
    assert len(graph) == 1


def test_duplicate_task(graph):

    assert not graph.add_task(1)

    assert len(graph) == 5


def test_get_tasks(graph):

    assert graph.get_tasks() == [
        1, 2, 3, 4, 5
    ]


@pytest.mark.parametrize(
    "task_id",
    [0, -1, True, "1"]
)
def test_invalid_task_id(task_id):

    graph = DirectedGraph()

    with pytest.raises(ValueError):

        graph.add_task(task_id)


# ========================================
# DEPENDENCIES
# ========================================

def test_add_dependency(graph):

    assert graph.add_dependency(1, 2)

    assert graph.has_dependency(1, 2)

    assert graph.edge_count == 1

    assert graph.is_valid()


def test_duplicate_dependency(graph):

    graph.add_dependency(1, 2)

    assert not graph.add_dependency(1, 2)

    assert graph.edge_count == 1


def test_direct_prerequisites(graph):

    graph.add_dependency(1, 3)

    graph.add_dependency(2, 3)

    assert graph.get_prerequisites(3) == [
        1, 2
    ]


def test_direct_dependents(graph):

    graph.add_dependency(1, 2)

    graph.add_dependency(1, 3)

    assert graph.get_dependents(1) == [
        2, 3
    ]


def test_missing_task_rejected(graph):

    with pytest.raises(ValueError):

        graph.add_dependency(1, 99)


def test_self_dependency_rejected(graph):

    with pytest.raises(ValueError):

        graph.add_dependency(1, 1)

    assert graph.edge_count == 0


# ========================================
# CYCLE DETECTION
# ========================================

def test_two_node_cycle_rejected(graph):

    graph.add_dependency(1, 2)

    with pytest.raises(ValueError):

        graph.add_dependency(2, 1)

    assert graph.is_valid()


def test_indirect_cycle_rejected(graph):

    graph.add_dependency(1, 2)

    graph.add_dependency(2, 3)

    graph.add_dependency(3, 4)

    with pytest.raises(ValueError):

        graph.add_dependency(4, 1)

    assert graph.edge_count == 3

    assert graph.is_valid()


def test_cycle_rejection_preserves_graph(graph):

    graph.add_dependency(1, 2)

    graph.add_dependency(2, 3)

    original = graph.get_edges()

    with pytest.raises(ValueError):

        graph.add_dependency(3, 1)

    assert graph.get_edges() == original


def test_valid_graph_has_no_cycle(graph):

    graph.add_dependency(1, 2)

    graph.add_dependency(2, 3)

    assert not graph.has_cycle()


# ========================================
# PATH SEARCH
# ========================================

def test_indirect_path(graph):

    graph.add_dependency(1, 2)

    graph.add_dependency(2, 3)

    assert graph.has_path(1, 3)


def test_missing_path(graph):

    graph.add_dependency(1, 2)

    assert not graph.has_path(2, 1)


def test_all_prerequisites(graph):

    graph.add_dependency(1, 2)

    graph.add_dependency(2, 3)

    graph.add_dependency(4, 3)

    assert graph.get_all_prerequisites(3) == [
        1, 2, 4
    ]


def test_all_dependents(graph):

    graph.add_dependency(1, 2)

    graph.add_dependency(2, 3)

    graph.add_dependency(1, 4)

    assert graph.get_all_dependents(1) == [
        2, 3, 4
    ]


# ========================================
# TOPOLOGICAL SORT
# ========================================

def test_topological_chain():

    graph = DirectedGraph()

    for task_id in range(1, 5):

        graph.add_task(task_id)

    graph.add_dependency(1, 2)

    graph.add_dependency(2, 3)

    graph.add_dependency(3, 4)

    assert graph.topological_sort() == [
        1, 2, 3, 4
    ]


def test_topological_multiple_dependencies(graph):

    graph.add_dependency(1, 3)

    graph.add_dependency(2, 3)

    graph.add_dependency(3, 4)

    graph.add_dependency(3, 5)

    ordered = graph.topological_sort()

    positions = {

        task_id: index

        for index, task_id in enumerate(ordered)

    }

    for prerequisite, dependent in graph.get_edges():

        assert (
            positions[prerequisite]
            < positions[dependent]
        )

    assert len(ordered) == 5


def test_disconnected_tasks(graph):

    graph.add_dependency(1, 2)

    ordered = graph.topological_sort()

    assert set(ordered) == {
        1, 2, 3, 4, 5
    }

    assert ordered.index(1) < ordered.index(2)


# ========================================
# READY AND BLOCKED TASKS
# ========================================

def test_initial_ready_tasks(graph):

    graph.add_dependency(1, 2)

    graph.add_dependency(2, 3)

    assert graph.get_ready_tasks() == [
        1, 4, 5
    ]


def test_ready_after_completion(graph):

    graph.add_dependency(1, 2)

    graph.add_dependency(2, 3)

    assert graph.get_ready_tasks({1}) == [
        2, 4, 5
    ]


def test_multiple_prerequisites_required(graph):

    graph.add_dependency(1, 3)

    graph.add_dependency(2, 3)

    assert 3 not in graph.get_ready_tasks({1})

    assert 3 in graph.get_ready_tasks({1, 2})


def test_blocked_tasks(graph):

    graph.add_dependency(1, 2)

    graph.add_dependency(2, 3)

    assert graph.get_blocked_tasks() == [
        2, 3
    ]


def test_missing_prerequisites(graph):

    graph.add_dependency(1, 3)

    graph.add_dependency(2, 3)

    assert graph.get_missing_prerequisites(
        3, {1}
    ) == [2]


def test_completed_tasks_excluded(graph):

    assert graph.get_ready_tasks(
        {1, 2, 3, 4, 5}
    ) == []

    assert graph.get_blocked_tasks(
        {1, 2, 3, 4, 5}
    ) == []


def test_unknown_completed_task_rejected(graph):

    with pytest.raises(ValueError):

        graph.get_ready_tasks({99})


# ========================================
# REMOVE DEPENDENCIES AND TASKS
# ========================================

def test_remove_dependency(graph):

    graph.add_dependency(1, 2)

    assert graph.remove_dependency(1, 2)

    assert not graph.has_dependency(1, 2)

    assert graph.edge_count == 0

    assert graph.is_valid()


def test_remove_missing_dependency(graph):

    assert not graph.remove_dependency(1, 2)

    assert graph.edge_count == 0


def test_remove_task_with_dependencies(graph):

    graph.add_dependency(1, 2)

    graph.add_dependency(2, 3)

    graph.add_dependency(4, 2)

    assert graph.remove_task(2)

    assert not graph.contains(2)

    assert graph.edge_count == 0

    assert graph.is_valid()


def test_remove_missing_task(graph):

    assert not graph.remove_task(99)

    assert len(graph) == 5


def test_remove_dependency_unblocks_task(graph):

    graph.add_dependency(1, 2)

    assert 2 not in graph.get_ready_tasks()

    graph.remove_dependency(1, 2)

    assert 2 in graph.get_ready_tasks()


def test_clear_graph(graph):

    graph.add_dependency(1, 2)

    graph.clear()

    assert len(graph) == 0

    assert graph.edge_count == 0

    assert graph.is_valid()


# ========================================
# LARGE GRAPH TESTS
# ========================================

def test_large_graph_1000_tasks():

    graph = DirectedGraph()

    for task_id in range(1, 1001):

        graph.add_task(task_id)

    for task_id in range(1, 1000):

        graph.add_dependency(
            task_id,
            task_id + 1
        )

    assert len(graph) == 1000

    assert graph.edge_count == 999

    assert graph.topological_sort() == list(
        range(1, 1001)
    )

    assert graph.is_valid()


def test_large_indirect_cycle():

    graph = DirectedGraph()

    for task_id in range(1, 1001):

        graph.add_task(task_id)

    for task_id in range(1, 1000):

        graph.add_dependency(
            task_id,
            task_id + 1
        )

    with pytest.raises(ValueError):

        graph.add_dependency(1000, 1)

    assert graph.is_valid()
