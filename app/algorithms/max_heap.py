
from dataclasses import dataclass
import math


@dataclass(frozen=True)
class HeapEntry:

    task_id: int

    priority: float


class MaxHeap:

    def __init__(self, entries=None):

        self._heap = []

        self._positions = {}

        if entries is not None:

            self.build_heap(entries)


    def __len__(self):

        return len(self._heap)


    def is_empty(self):

        return len(self._heap) == 0


    # ========================================
    # INPUT VALIDATION
    # ========================================

    @staticmethod
    def validate_entry(task_id, priority):

        if type(task_id) is not int or task_id <= 0:

            raise ValueError(
                "Task ID must be a positive integer."
            )

        if type(priority) not in (int, float):

            raise ValueError(
                "Priority must be numeric."
            )

        if not 0 <= priority <= 100:

            raise ValueError(
                "Priority must be between 0 and 100."
            )

        if not math.isfinite(priority):

            raise ValueError(
                "Priority must be finite."
            )

        return HeapEntry(
            task_id,
            float(priority)
        )


    # ========================================
    # HEAP INDEX CALCULATIONS
    # ========================================

    @staticmethod
    def parent(index):

        return (index - 1) // 2


    @staticmethod
    def left_child(index):

        return 2 * index + 1


    @staticmethod
    def right_child(index):

        return 2 * index + 2


    # ========================================
    # PRIORITY COMPARISON
    # ========================================

    @staticmethod
    def higher_priority(first, second):

        if first.priority != second.priority:

            return first.priority > second.priority

        # Deterministic tie-breaking.

        return first.task_id < second.task_id


    # ========================================
    # SWAP HEAP ENTRIES
    # ========================================

    def swap(self, first, second):

        self._heap[first], self._heap[second] = (
            self._heap[second],
            self._heap[first]
        )

        self._positions[
            self._heap[first].task_id
        ] = first

        self._positions[
            self._heap[second].task_id
        ] = second


    # ========================================
    # MOVE ENTRY UPWARD
    # ========================================

    def sift_up(self, index):

        while index > 0:

            parent = self.parent(index)

            if not self.higher_priority(
                self._heap[index],
                self._heap[parent]
            ):

                break

            self.swap(index, parent)

            index = parent


    # ========================================
    # MOVE ENTRY DOWNWARD
    # ========================================

    def sift_down(self, index):

        size = len(self._heap)

        while True:

            largest = index

            left = self.left_child(index)

            right = self.right_child(index)

            if (
                left < size
                and self.higher_priority(
                    self._heap[left],
                    self._heap[largest]
                )
            ):

                largest = left

            if (
                right < size
                and self.higher_priority(
                    self._heap[right],
                    self._heap[largest]
                )
            ):

                largest = right

            if largest == index:

                break

            self.swap(index, largest)

            index = largest


    # ========================================
    # INSERT TASK
    # ========================================

    def insert(self, task_id, priority):

        entry = self.validate_entry(
            task_id,
            priority
        )

        if task_id in self._positions:

            raise ValueError(
                "Task already exists in the heap."
            )

        index = len(self._heap)

        self._heap.append(entry)

        self._positions[task_id] = index

        self.sift_up(index)

        return entry


    # ========================================
    # PEEK HIGHEST PRIORITY
    # ========================================

    def peek(self):

        if self.is_empty():

            return None

        return self._heap[0]


    # ========================================
    # EXTRACT HIGHEST PRIORITY
    # ========================================

    def extract_max(self):

        if self.is_empty():

            return None

        return self.remove(
            self._heap[0].task_id
        )


    # ========================================
    # FIND TASK
    # ========================================

    def get(self, task_id):

        index = self._positions.get(task_id)

        if index is None:

            return None

        return self._heap[index]


    def contains(self, task_id):

        return task_id in self._positions


    # ========================================
    # UPDATE PRIORITY
    # ========================================

    def update_priority(self, task_id, priority):

        entry = self.validate_entry(
            task_id,
            priority
        )

        index = self._positions.get(task_id)

        if index is None:

            raise ValueError(
                "Task not found in the heap."
            )

        previous = self._heap[index]

        self._heap[index] = entry

        if self.higher_priority(
            entry,
            previous
        ):

            self.sift_up(index)

        elif self.higher_priority(
            previous,
            entry
        ):

            self.sift_down(index)

        return entry


    # ========================================
    # REMOVE SPECIFIC TASK
    # ========================================

    def remove(self, task_id):

        index = self._positions.get(task_id)

        if index is None:

            return None

        removed = self._heap[index]

        last = self._heap.pop()

        del self._positions[task_id]

        if index == len(self._heap):

            return removed

        self._heap[index] = last

        self._positions[last.task_id] = index

        if (
            index > 0
            and self.higher_priority(
                self._heap[index],
                self._heap[self.parent(index)]
            )
        ):

            self.sift_up(index)

        else:

            self.sift_down(index)

        return removed


    # ========================================
    # BUILD HEAP IN O(n)
    # ========================================

    def build_heap(self, entries):

        new_heap = []

        new_positions = {}

        for task_id, priority in entries:

            entry = self.validate_entry(
                task_id,
                priority
            )

            if task_id in new_positions:

                raise ValueError(
                    "Duplicate task ID."
                )

            new_positions[task_id] = len(
                new_heap
            )

            new_heap.append(entry)

        self._heap = new_heap

        self._positions = new_positions

        for index in range(
            len(self._heap) // 2 - 1,
            -1,
            -1
        ):

            self.sift_down(index)


    # ========================================
    # NON-DESTRUCTIVE PRIORITY ORDER
    # ========================================

    def priority_order(self):

        copied = MaxHeap(
            [
                (entry.task_id, entry.priority)

                for entry in self._heap
            ]
        )

        results = []

        while not copied.is_empty():

            results.append(
                copied.extract_max()
            )

        return results


    # ========================================
    # CLEAR HEAP
    # ========================================

    def clear(self):

        self._heap.clear()

        self._positions.clear()


    # ========================================
    # VERIFY HEAP INVARIANTS
    # ========================================

    def is_valid(self):

        if len(self._heap) != len(self._positions):

            return False

        for index, entry in enumerate(self._heap):

            if self._positions.get(
                entry.task_id
            ) != index:

                return False

            left = self.left_child(index)

            right = self.right_child(index)

            for child in (left, right):

                if child < len(self._heap):

                    if self.higher_priority(
                        self._heap[child],
                        entry
                    ):

                        return False

        return True
