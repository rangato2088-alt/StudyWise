# StudyWise performance evaluation (Phase 24.4)

Source basis: app/algorithms/{avl_tree,max_heap,directed_graph,advanced_scheduling_engine,continuous_scheduling_engine}.py and app/services/{what_if_engine_service,what_if_comparison_service}.py in the supplied source export.

| Operation | Time | Auxiliary space | Reason |
|---|---|---|---|
| AVL insert/search/delete | O(log n) | O(log n) upper bound | Balanced height; recursive insertion/deletion |
| AVL insert n + inorder | O(n log n) | O(n) | n insertions, traversal and stored keys |
| Heap build | O(n) | O(n) | Bottom-up sift down; indexed position dictionary |
| Heap peek | O(1) | O(1) | Root access |
| Heap insert/extract/update | O(log n) amortized/expected | O(1) per operation excluding resizing/storage | Sift along height, expected dictionary access |
| Heap priority_order | O(n log n) | O(n) | Copy, then extract n times |
| Graph topological sort/cycle detection | O(V+E) | O(V) | Indegree table and deque; graph itself O(V+E) |
| Graph path search | O(V+E) | O(V+E) upper bound | Iterative DFS with possible duplicate stack entries |
| Add dependency | O(V+E) worst case | O(V+E) upper bound | Reverse path check before adding edge |
| Dynamic ready heap construction | O(V+E) scanning upper bound plus O(R log R) sorting and sum of priority evaluation costs | Depends on graph and evaluation caches | Repeated ready-task filtering and ranking |

The complete scheduler is not simply O(n log n): it repeatedly selects placements, recalculates scores, traverses dependencies, scans capacity windows and validates blocks. Its cost depends on tasks, edges, windows, session lengths, candidate attempts and generated blocks. What-if simulation calls the recovery engine for two placement policies across configured strategies; comparison runs baseline and adjusted simulations plus risk analysis and calendar comparison. No universal tight complexity is claimed without a separate full loop analysis.

## Method
- Three timed runs after one warm-up; median in milliseconds. Correctness assertions outside timing. Separate traced run measures Python allocations, not total RAM.
- AVL and heap: 100, 500, 1000, 5000 tasks, deterministic keys/priorities. Graph: same sizes, chain DAG (E=V-1), construction excluded. Measures topology, path search and cycle detection together; not dense graph behavior.
- Scheduling and comparison: 1, 5, 10, 20 independent synthetic tasks copied from a real test fixture snapshot, 60 minutes each. Fixed original capacity; no retained sessions in cloned snapshots. Comparison increases one task by 15 minutes. Database snapshot capture and HTTP latency excluded. No synthetic task is persisted.
- CSV outputs in artifacts/performance. Preserve measured output, Python version and hardware details for coursework. No arbitrary runtime threshold; correctness must pass. These tests do not establish production scalability or peak process RAM.
