
from datetime import datetime
from types import SimpleNamespace

from app.algorithms.max_heap import MaxHeap

from app.algorithms.priority_calculator import (
    PriorityCalculator
)

from app.algorithms.focus_capacity import (
    FocusCapacityCalculator
)

from app.algorithms.scheduling_engine import (
    SchedulingEngine
)


class AdvancedSchedulingEngine(SchedulingEngine):

    def __init__(self, foundation, capacity_provider):

        super().__init__(
            foundation,
            capacity_provider
        )

        self.current_time = capacity_provider.now

        self.dynamic_evaluations = {}

        self.priority_history = []

        self._rank_to_task = {}

        self._remaining_capacity_cache = {}


    # ========================================
    # REMAINING USABLE FOCUS CAPACITY
    # ========================================

    def remaining_focus_capacity(self, deadline=None):

        if deadline is not None:

            deadline = self.provider.normalize_datetime(
                deadline
            )

        key = (
            self.current_time,
            deadline
        )

        if key in self._remaining_capacity_cache:

            return self._remaining_capacity_cache[key]

        durations = []

        for window in self.provider.normal_windows:

            start = max(
                window.start,
                self.current_time
            )

            end = window.end

            if deadline is not None:

                end = min(
                    end,
                    deadline
                )

            if end > start:

                minutes = int(
                    (end - start).total_seconds() // 60
                )

                if minutes > 0:

                    durations.append(minutes)

        result = (
            FocusCapacityCalculator.calculate_intervals(
                durations,
                self.pattern
            )
        )

        capacity = result.focus_minutes

        self._remaining_capacity_cache[key] = capacity

        return capacity


    # ========================================
    # DYNAMIC SIX-FACTOR EVALUATION
    # ========================================

    def evaluate_task(
        self,
        task_id,
        completed,
        remaining
    ):

        unit = self.units[task_id]

        parent = self.parents[
            unit.main_task_id
        ]

        deadline = self.get_deadline(task_id)

        unfinished_successors = [

            successor

            for successor
            in self.graph.get_all_dependents(task_id)

            if successor not in completed

        ]

        result = PriorityCalculator.evaluate(

            importance=parent.importance,

            difficulty=unit.difficulty,

            remaining_focus_minutes=remaining[task_id],

            usable_focus_minutes=(
                self.remaining_focus_capacity(
                    deadline
                )
            ),

            unfinished_successor_count=(
                len(unfinished_successors)
            ),

            created_at=unit.created_at_utc,

            now=self.current_time,

            deadline=deadline

        )

        self.dynamic_evaluations[task_id] = result

        return result


    # ========================================
    # STABLE TIE-BREAKING
    # ========================================

    def tie_break_key(self, task_id):

        deadline = self.get_deadline(task_id)

        created_at = self.provider.normalize_datetime(
            self.units[task_id].created_at_utc
        )

        return (

            deadline is None,

            deadline or datetime.max,

            created_at,

            task_id

        )


    # ========================================
    # BUILD DYNAMIC PRIORITY HEAP
    # ========================================

    def build_ready_heap(self, completed, remaining):

        ready_ids = [

            task_id

            for task_id
            in self.graph.get_ready_tasks(completed)

            if remaining.get(task_id, 0) > 0

        ]

        ranked_ids = sorted(

            ready_ids,

            key=self.tie_break_key

        )

        self._rank_to_task = {}

        entries = []

        for rank, task_id in enumerate(
            ranked_ids,
            start=1
        ):

            result = self.evaluate_task(

                task_id,

                completed,

                remaining

            )

            self._rank_to_task[rank] = task_id

            entries.append(

                (
                    rank,
                    result.priority_score
                )

            )

            self.priority_history.append({

                "task_id": task_id,

                "evaluated_at": self.current_time,

                "remaining_minutes": remaining[task_id],

                "priority_score": result.priority_score

            })

        return MaxHeap(entries)


    # ========================================
    # SELECT HIGHEST FEASIBLE TASK
    # ========================================

    def select_task(
        self,
        heap,
        remaining,
        cursor,
        window_end
    ):

        while not heap.is_empty():

            entry = heap.extract_max()

            task_id = self._rank_to_task[
                entry.task_id
            ]

            unit = self.units[task_id]

            available = self.get_usable_minutes(

                task_id,

                cursor,

                window_end

            )

            if available <= 0:

                continue

            required = remaining[task_id]

            if not unit.splitting_allowed:

                if required <= available:

                    return task_id, required

                continue

            duration = min(

                required,

                available,

                self.pattern.focus_minutes

            )

            if duration > 0:

                return task_id, duration

        return None


    # ========================================
    # REFRESH PRIORITY AT SELECTION TIME
    # ========================================

    def select_at_time(
        self,
        completed,
        remaining,
        cursor,
        window_end
    ):

        if cursor != self.current_time:

            self._remaining_capacity_cache.clear()

        self.current_time = cursor

        heap = self.build_ready_heap(

            completed,

            remaining

        )

        return self.select_task(

            heap,

            remaining,

            cursor,

            window_end

        )


    # ========================================
    # GENERATE AND VALIDATE SCHEDULE
    # ========================================

    def generate(self):

        from app.algorithms.scheduling_engine import (
            ScheduledBlock,
            ScheduleResult
        )

        from app.algorithms.schedule_validator import (
            ScheduleValidator
        )

        from datetime import timedelta

        self.current_time = self.provider.now

        self.priority_history.clear()

        self.dynamic_evaluations.clear()

        self._remaining_capacity_cache.clear()

        completed = set(
            self.foundation["completed_task_ids"]
        )

        initially_completed = completed.copy()

        remaining = {

            task_id: self.units[task_id]
            .remaining_focus_minutes

            for task_id
            in self.foundation["pending_task_ids"]

        }

        blocks = []

        for window in self.provider.normal_windows:

            cursor = window.start

            selected = self.select_at_time(

                completed,
                remaining,
                cursor,
                window.end

            )

            while selected is not None:

                task_id, duration = selected

                end = cursor + timedelta(
                    minutes=duration
                )

                blocks.append(

                    ScheduledBlock(
                        "STUDY",
                        cursor,
                        end,
                        task_id
                    )

                )

                remaining[task_id] -= duration

                if remaining[task_id] == 0:

                    completed.add(task_id)

                cursor = end

                break_end = cursor + timedelta(

                    minutes=self.pattern.break_minutes

                )

                if break_end >= window.end:

                    break

                selected = self.select_at_time(

                    completed,
                    remaining,
                    break_end,
                    window.end

                )

                if selected is None:

                    break

                if break_end > cursor:

                    blocks.append(

                        ScheduledBlock(
                            "BREAK",
                            cursor,
                            break_end
                        )

                    )

                cursor = break_end

        result = ScheduleResult(

            blocks=tuple(blocks),

            remaining_minutes=remaining,

            planned_completed_ids=tuple(

                sorted(
                    completed - initially_completed
                )

            ),

            total_focus_minutes=sum(

                block.minutes

                for block in blocks

                if block.kind == "STUDY"

            ),

            total_break_minutes=sum(

                block.minutes

                for block in blocks

                if block.kind == "BREAK"

            )

        )

        ScheduleValidator.validate(

            result,

            self.foundation,

            self.provider

        )

        return result
