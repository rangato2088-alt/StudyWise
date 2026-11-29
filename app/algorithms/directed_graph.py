
from collections import deque


class DirectedGraph:

    def __init__(self):

        self._adjacency = {}

        self._prerequisites = {}

        self._edge_count = 0


    def __len__(self):

        return len(self._adjacency)


    @property
    def edge_count(self):

        return self._edge_count


    # ========================================
    # VALIDATE TASK ID
    # ========================================

    @staticmethod
    def validate_task_id(task_id):

        if type(task_id) is not int or task_id <= 0:

            raise ValueError(
                "Task ID must be a positive integer."
            )


    def require_task(self, task_id):

        self.validate_task_id(task_id)

        if task_id not in self._adjacency:

            raise ValueError(
                "Task does not exist in the graph."
            )


    # ========================================
    # ADD TASK NODE
    # ========================================

    def add_task(self, task_id):

        self.validate_task_id(task_id)

        if task_id in self._adjacency:

            return False

        self._adjacency[task_id] = set()

        self._prerequisites[task_id] = set()

        return True


    def contains(self, task_id):

        self.validate_task_id(task_id)

        return task_id in self._adjacency


    def get_tasks(self):

        return sorted(self._adjacency)


    # ========================================
    # PATH SEARCH USING ITERATIVE DFS
    # ========================================

    def has_path(self, source_id, target_id):

        self.require_task(source_id)

        self.require_task(target_id)

        visited = set()

        stack = [source_id]

        while stack:

            current = stack.pop()

            if current == target_id:

                return True

            if current in visited:

                continue

            visited.add(current)

            for dependent in self._adjacency[current]:

                if dependent not in visited:

                    stack.append(dependent)

        return False


    # ========================================
    # ADD DEPENDENCY
    # ========================================

    def add_dependency(
        self,
        prerequisite_id,
        dependent_id
    ):

        self.require_task(prerequisite_id)

        self.require_task(dependent_id)

        if prerequisite_id == dependent_id:

            raise ValueError(
                "A task cannot depend on itself."
            )

        if dependent_id in self._adjacency[
            prerequisite_id
        ]:

            return False

        # Adding A -> B creates a cycle if
        # B already has a path back to A.

        if self.has_path(
            dependent_id,
            prerequisite_id
        ):

            raise ValueError(
                "This dependency would create "
                "a circular dependency."
            )

        self._adjacency[
            prerequisite_id
        ].add(dependent_id)

        self._prerequisites[
            dependent_id
        ].add(prerequisite_id)

        self._edge_count += 1

        return True


    # ========================================
    # CHECK DEPENDENCY
    # ========================================

    def has_dependency(
        self,
        prerequisite_id,
        dependent_id
    ):

        self.require_task(prerequisite_id)

        self.require_task(dependent_id)

        return dependent_id in self._adjacency[
            prerequisite_id
        ]


    # ========================================
    # REMOVE DEPENDENCY
    # ========================================

    def remove_dependency(
        self,
        prerequisite_id,
        dependent_id
    ):

        self.require_task(prerequisite_id)

        self.require_task(dependent_id)

        if dependent_id not in self._adjacency[
            prerequisite_id
        ]:

            return False

        self._adjacency[
            prerequisite_id
        ].remove(dependent_id)

        self._prerequisites[
            dependent_id
        ].remove(prerequisite_id)

        self._edge_count -= 1

        return True


    # ========================================
    # REMOVE TASK AND ASSOCIATED EDGES
    # ========================================

    def remove_task(self, task_id):

        self.validate_task_id(task_id)

        if task_id not in self._adjacency:

            return False

        outgoing = self._adjacency[task_id].copy()

        incoming = self._prerequisites[
            task_id
        ].copy()

        for dependent_id in outgoing:

            self.remove_dependency(
                task_id,
                dependent_id
            )

        for prerequisite_id in incoming:

            self.remove_dependency(
                prerequisite_id,
                task_id
            )

        del self._adjacency[task_id]

        del self._prerequisites[task_id]

        return True


    # ========================================
    # DIRECT PREREQUISITES AND DEPENDENTS
    # ========================================

    def get_prerequisites(self, task_id):

        self.require_task(task_id)

        return sorted(
            self._prerequisites[task_id]
        )


    def get_dependents(self, task_id):

        self.require_task(task_id)

        return sorted(
            self._adjacency[task_id]
        )


    # ========================================
    # ALL INDIRECT PREREQUISITES
    # ========================================

    def get_all_prerequisites(self, task_id):

        self.require_task(task_id)

        visited = set()

        stack = list(
            self._prerequisites[task_id]
        )

        while stack:

            current = stack.pop()

            if current in visited:

                continue

            visited.add(current)

            stack.extend(
                self._prerequisites[current]
            )

        return sorted(visited)


    # ========================================
    # ALL DOWNSTREAM DEPENDENTS
    # ========================================

    def get_all_dependents(self, task_id):

        self.require_task(task_id)

        visited = set()

        stack = list(
            self._adjacency[task_id]
        )

        while stack:

            current = stack.pop()

            if current in visited:

                continue

            visited.add(current)

            stack.extend(
                self._adjacency[current]
            )

        return sorted(visited)


    # ========================================
    # TOPOLOGICAL SORT - KAHN'S ALGORITHM
    # ========================================

    def topological_sort(self):

        in_degree = {

            task_id: len(prerequisites)

            for task_id, prerequisites
            in self._prerequisites.items()

        }

        queue = deque(

            task_id

            for task_id in self._adjacency

            if in_degree[task_id] == 0

        )

        ordered = []

        while queue:

            current = queue.popleft()

            ordered.append(current)

            for dependent in self._adjacency[current]:

                in_degree[dependent] -= 1

                if in_degree[dependent] == 0:

                    queue.append(dependent)

        if len(ordered) != len(self._adjacency):

            raise ValueError(
                "Circular dependency detected."
            )

        return ordered


    # ========================================
    # DETECT CYCLES
    # ========================================

    def has_cycle(self):

        try:

            self.topological_sort()

            return False

        except ValueError:

            return True


    # ========================================
    # VALIDATE COMPLETED TASK COLLECTION
    # ========================================

    def normalize_completed(self, completed_tasks):

        completed = set()

        for task_id in completed_tasks:

            self.require_task(task_id)

            completed.add(task_id)

        return completed


    # ========================================
    # IDENTIFY READY TASKS
    # ========================================

    def get_ready_tasks(self, completed_tasks=()):

        completed = self.normalize_completed(
            completed_tasks
        )

        ready = []

        for task_id, prerequisites in (
            self._prerequisites.items()
        ):

            if task_id in completed:

                continue

            if prerequisites.issubset(completed):

                ready.append(task_id)

        return sorted(ready)


    # ========================================
    # IDENTIFY BLOCKED TASKS
    # ========================================

    def get_blocked_tasks(self, completed_tasks=()):

        completed = self.normalize_completed(
            completed_tasks
        )

        blocked = []

        for task_id, prerequisites in (
            self._prerequisites.items()
        ):

            if task_id in completed:

                continue

            if not prerequisites.issubset(completed):

                blocked.append(task_id)

        return sorted(blocked)


    # ========================================
    # FIND UNFINISHED PREREQUISITES
    # ========================================

    def get_missing_prerequisites(
        self,
        task_id,
        completed_tasks=()
    ):

        self.require_task(task_id)

        completed = self.normalize_completed(
            completed_tasks
        )

        return sorted(

            self._prerequisites[task_id]
            - completed

        )


    # ========================================
    # EXPORT GRAPH EDGES
    # ========================================

    def get_edges(self):

        return sorted(

            (prerequisite, dependent)

            for prerequisite, dependents
            in self._adjacency.items()

            for dependent in dependents

        )


    # ========================================
    # CLEAR GRAPH
    # ========================================

    def clear(self):

        self._adjacency.clear()

        self._prerequisites.clear()

        self._edge_count = 0


    # ========================================
    # VERIFY GRAPH INVARIANTS
    # ========================================

    def is_valid(self):

        if set(self._adjacency) != set(
            self._prerequisites
        ):

            return False

        counted_edges = 0

        for prerequisite, dependents in (
            self._adjacency.items()
        ):

            for dependent in dependents:

                if dependent == prerequisite:

                    return False

                if dependent not in self._adjacency:

                    return False

                if prerequisite not in (
                    self._prerequisites[dependent]
                ):

                    return False

                counted_edges += 1

        for dependent, prerequisites in (
            self._prerequisites.items()
        ):

            for prerequisite in prerequisites:

                if prerequisite not in self._adjacency:

                    return False

                if dependent not in (
                    self._adjacency[prerequisite]
                ):

                    return False

        if counted_edges != self._edge_count:

            return False

        return not self.has_cycle()
