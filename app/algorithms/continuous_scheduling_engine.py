from app.algorithms.continuous_schedule_validator import ContinuousScheduleValidator

from datetime import timedelta

from app.algorithms.advanced_scheduling_engine import (
    AdvancedSchedulingEngine
)

from app.algorithms.focus_capacity import (
    FocusCapacityCalculator
)

from app.algorithms.scheduling_engine import (
    ScheduledBlock,
    ScheduleResult
)

from app.algorithms.max_heap import MaxHeap


class ContinuousSchedulingEngine(AdvancedSchedulingEngine):

    STRATEGIES = (
        "DYNAMIC_PRIORITY",
        "EARLIEST_DEADLINE",
        "SHORTEST_WORKLOAD"
    )

    def __init__(
        self,
        foundation,
        capacity_provider,
        strategy="DYNAMIC_PRIORITY"
    ):

        super().__init__(
            foundation,
            capacity_provider
        )

        if strategy not in self.STRATEGIES:

            raise ValueError(
                "Invalid scheduling strategy."
            )

        self.strategy = strategy

    # ========================================
    # BUILD PRIORITY HEAP
    # ========================================

    def build_ready_heap(self, completed, remaining):

        if self.strategy == "DYNAMIC_PRIORITY":

            return super().build_ready_heap(
                completed,
                remaining
            )

        ready = [

            task_id

            for task_id in self.graph.get_ready_tasks(
                completed
            )

            if remaining.get(task_id, 0) > 0

        ]

        if self.strategy == "EARLIEST_DEADLINE":

            ready.sort(key=self.tie_break_key)

        else:

            ready.sort(
                key=lambda task_id: (
                    remaining[task_id],
                    self.tie_break_key(task_id)
                )
            )

        self._rank_to_task = {

            rank: task_id

            for rank, task_id in enumerate(
                ready,
                start=1
            )

        }

        return MaxHeap([

            (rank, 100)

            for rank in self._rank_to_task

        ])

    # ========================================
    # REQUIRED TIME INCLUDING BREAKS
    # ========================================

    def required_minutes(self, focus_minutes):

        return (
            FocusCapacityCalculator
            .required_continuous_minutes(
                focus_minutes,
                self.pattern
            )
        )

    # ========================================
    # SEARCH LATER CONTINUOUS WINDOWS
    # ========================================

    def has_future_continuous_window(
        self,
        task_id,
        focus_minutes,
        window_index
    ):

        required = self.required_minutes(
            focus_minutes
        )

        for window in self.provider.normal_windows[
            window_index + 1:
        ]:

            available = self.get_usable_minutes(
                task_id,
                window.start,
                window.end
            )

            if available >= required:

                return True

        return False

    # ========================================
    # SELECT TASK AND FOCUS DURATION
    # ========================================

    def select_placement(
        self,
        completed,
        remaining,
        cursor,
        window_index
    ):

        window = self.provider.normal_windows[
            window_index
        ]

        if self.current_time != cursor:

            self._remaining_capacity_cache.clear()

        self.current_time = cursor

        heap = self.build_ready_heap(
            completed,
            remaining
        )

        while not heap.is_empty():

            entry = heap.extract_max()

            task_id = self._rank_to_task[
                entry.task_id
            ]

            required_focus = remaining[task_id]

            unit = self.units[task_id]

            available = self.get_usable_minutes(
                task_id,
                cursor,
                window.end
            )

            if available <= 0:

                continue

            required_total = self.required_minutes(
                required_focus
            )

            # Preferred option:
            # Complete the task in this window.

            if required_total <= available:

                return task_id, required_focus

            # Unsplittable tasks cannot be
            # partially allocated.

            if not unit.splitting_allowed:

                continue

            # Prefer a later continuous placement
            # rather than unnecessary fragmentation.

            if self.has_future_continuous_window(
                task_id,
                required_focus,
                window_index
            ):

                continue

            # Fragmentation is allowed and
            # no later continuous window was found.

            capacity = FocusCapacityCalculator.calculate(
                available,
                self.pattern
            )

            duration = min(
                required_focus,
                capacity.focus_minutes
            )

            if duration > 0:

                return task_id, duration

        return None

    # ========================================
    # CREATE STUDY AND BREAK SEQUENCE
    # ========================================

    def allocate_task(
        self,
        blocks,
        task_id,
        focus_minutes,
        cursor
    ):

        required = self.required_minutes(
            focus_minutes
        )

        sequence = (
            FocusCapacityCalculator
            .build_continuous_task(
                focus_minutes,
                required,
                self.pattern
            )
        )

        for item in sequence:

            end = cursor + timedelta(
                minutes=item.minutes
            )

            blocks.append(
                ScheduledBlock(
                    kind=item.kind,
                    start=cursor,
                    end=end,
                    task_id=(
                        task_id
                        if item.kind == "STUDY"
                        else None
                    )
                )
            )

            cursor = end

        return cursor

    # ========================================
    # GENERATE CORRECTED SCHEDULE
    # ========================================

    def generate(self):

        self.current_time = self.provider.now

        self.priority_history.clear()
        self.dynamic_evaluations.clear()
        self._remaining_capacity_cache.clear()

        completed = set(
            self.foundation["completed_task_ids"]
        )

        initially_completed = completed.copy()

        remaining = {

            task_id: self.units[
                task_id
            ].remaining_focus_minutes

            for task_id
            in self.foundation["pending_task_ids"]

        }

        blocks = []

        for index, window in enumerate(
            self.provider.normal_windows
        ):

            cursor = window.start

            selected = self.select_placement(
                completed,
                remaining,
                cursor,
                index
            )

            while selected is not None:

                task_id, duration = selected

                cursor = self.allocate_task(
                    blocks,
                    task_id,
                    duration,
                    cursor
                )

                remaining[task_id] -= duration

                if remaining[task_id] == 0:

                    completed.add(task_id)

                break_end = cursor + timedelta(
                    minutes=self.pattern.break_minutes
                )

                if break_end >= window.end:

                    break

                selected = self.select_placement(
                    completed,
                    remaining,
                    break_end,
                    index
                )

                if selected is None:

                    break

                # Break between different placements.

                if break_end > cursor:

                    blocks.append(
                        ScheduledBlock(
                            kind="BREAK",
                            start=cursor,
                            end=break_end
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

        ContinuousScheduleValidator.validate(
            result,
            self.foundation,
            self.provider
        )

        return result
