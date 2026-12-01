"""Reproducible benchmarks of production algorithms; no machine-specific time limits."""
import csv
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from statistics import median
from time import perf_counter_ns
import tracemalloc

from app.algorithms.avl_tree import AVLTree
from app.algorithms.max_heap import MaxHeap
from app.algorithms.directed_graph import DirectedGraph
from app.services.what_if_snapshot_service import freeze
from app.services.what_if_engine_service import simulate_snapshot
from app.services.what_if_comparison_service import compare_snapshot
from test_what_if_engine import app, students, browser_student, student, scenario, capture

OUTPUT = Path('artifacts/performance')


def measure(name, n, operation, validate):
    validate(operation())  # warm-up, correctness
    samples = []
    for _ in range(3):
        start = perf_counter_ns()
        result = operation()
        samples.append((perf_counter_ns() - start) / 1e6)
        validate(result)
        del result
    tracemalloc.start()
    try:
        result = operation()
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    validate(result)
    print(f'{name}: n={n}, median={median(samples):.3f} ms, peak={peak} bytes')
    return [name, n, *samples, median(samples), peak]


def save(name, rows):
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with (OUTPUT / (name + '.csv')).open('w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow(['benchmark','tasks','run1_ms','run2_ms','run3_ms','median_ms','peak_python_bytes'])
        writer.writerows(rows)


def test_avl_deadline_scaling():
    rows = []
    for n in (100, 500, 1000, 5000):
        keys = [(datetime(2030,1,1) + timedelta(minutes=(i*37)%n), i) for i in range(1,n+1)]
        expected = sorted(keys)
        def operation():
            tree = AVLTree()
            for deadline, task_id in keys:
                tree.insert(deadline, task_id)
            return tree, tree.inorder()
        def validate(result):
            tree, ordered = result
            assert ordered == expected
            assert tree.is_valid()
            assert tree.earliest_deadline() == expected[0]
        rows.append(measure('avl_insert_and_inorder',n,operation,validate))
    save('avl', rows)


def test_heap_priority_scaling():
    rows = []
    for n in (100, 500, 1000, 5000):
        entries = [(i, (i*37)%101) for i in range(1,n+1)]
        expected = sorted(entries,key=lambda x:(-x[1],x[0]))
        def operation():
            heap = MaxHeap(entries)
            return heap, heap.priority_order()
        def validate(result):
            heap, ordered = result
            assert heap.is_valid() and len(heap) == n
            assert [(x.task_id,x.priority) for x in ordered] == expected
        rows.append(measure('heap_build_and_priority_order',n,operation,validate))
    save('heap',rows)


def test_dependency_scaling():
    rows = []
    for n in (100, 500, 1000, 5000):
        graph = DirectedGraph()
        for i in range(1,n+1):
            graph.add_task(i)
        for i in range(1,n):
            graph.add_dependency(i,i+1)
        def operation():
            return graph.topological_sort(), graph.has_path(1,n), graph.has_cycle()
        def validate(result):
            assert result == (list(range(1,n+1)), True, False)
        rows.append(measure('graph_topology_path_cycle',n,operation,validate))
    save('graph',rows)


def scaled_snapshot(original, n):
    # Copy only existing valid task shape; keep actual captured capacity fixed.
    unit = next(iter(original.units.values()))
    parent = original.parents[unit['main_task_id']]
    parents, units = {}, {}
    for i in range(1,n+1):
        parents[i] = {**parent,'main_task_id':i,'title':f'Benchmark task {i}'}
        units[i] = {**unit,'task_id':i,'main_task_id':i,'remaining_focus_minutes':60}
    adjustments = {k: () for k in original.adjustments}
    return replace(original, parents=freeze(parents), units=freeze(units), dependencies=(),
                   approved_blocks=(), adjustments=freeze(adjustments), pending_activity_count=0)


def test_scheduling_scaling(student, scenario):
    original = capture(student, scenario)
    rows = []
    for n in (1,5,10,20):
        snapshot = scaled_snapshot(original,n)
        def validate(result):
            assert result['capacity_mode'] == 'PROJECTED_ONLY'
            assert result['total_remaining_focus_minutes'] == n*60
            assert result['scheduled_focus_minutes'] + result['unscheduled_focus_minutes'] == n*60
        rows.append(measure('projected_scheduling',n,lambda:simulate_snapshot(snapshot),validate))
    save('scheduling',rows)


def test_what_if_scaling(student, scenario):
    original = capture(student, scenario)
    rows = []
    for n in (1,5,10,20):
        snapshot = scaled_snapshot(original,n)
        snapshot = replace(snapshot, adjustments=freeze({**snapshot.adjustments,
            'workload': ({'task_id': 1, 'proposed_remaining_focus_minutes': 75},)}))
        def validate(result):
            assert result['capacity_mode'] == 'PROJECTED_ONLY'
            assert result['metric_deltas']['total_remaining_focus_minutes'] == 15
            assert result['baseline']['metrics']['total_remaining_focus_minutes'] == n*60
            assert result['simulated']['metrics']['total_remaining_focus_minutes'] == n*60+15
        rows.append(measure('what_if_workload_comparison',n,lambda:compare_snapshot(snapshot),validate))
    save('what_if',rows)
