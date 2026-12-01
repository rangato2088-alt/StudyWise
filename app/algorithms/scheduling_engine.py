
from dataclasses import dataclass
from datetime import datetime, timedelta

from app.algorithms.max_heap import MaxHeap

from app.algorithms.focus_capacity import (
    FocusCapacityCalculator
)


@dataclass(frozen=True)
class ScheduledBlock:

    kind: str
    start: datetime
    end: datetime
    task_id: int | None = None

    @property
    def minutes(self):

        return int(
            (self.end - self.start).total_seconds() // 60
        )


@dataclass(frozen=True)
class ScheduleResult:

    blocks: tuple
    remaining_minutes: dict
    planned_completed_ids: tuple
    total_focus_minutes: int
    total_break_minutes: int

    @property
    def total_unscheduled_minutes(self):

        return sum(
            self.remaining_minutes.values()
        )


class SchedulingEngine:

    def __init__(self, foundation, capacity_provider):

        self.foundation = foundation

        self.provider = capacity_provider

        self.graph = foundation["graph"]

        self.units = foundation["units"]

        self.parents = foundation["parents"]

        self.evaluations = foundation[
            "priority_evaluations"
        ]

        self.pattern = capacity_provider.pattern

        FocusCapacityCalculator.validate_pattern(
            self.pattern
        )


    # ========================================
    # GET TASK DEADLINE
    # ========================================

    def get_deadline(self, task_id):

        unit = self.units[task_id]

        parent = self.parents[
            unit.main_task_id
        ]

        deadline = parent.deadline_at_utc

        if deadline is None:

            return None

        return self.provider.normalize_datetime(
            deadline
        )


    # ========================================
    # BUILD ELIGIBLE TASK HEAP
    # ========================================

    def build_ready_heap(self, completed, remaining):

        ready_ids = self.graph.get_ready_tasks(
            completed
        )

        return MaxHeap([

            (
                task_id,
                self.evaluations[task_id].priority_score
            )

            for task_id in ready_ids

            if remaining.get(task_id, 0) > 0

        ])


    # ========================================
    # CALCULATE TASK-SPECIFIC AVAILABLE TIME
    # ========================================

    def get_usable_minutes(
        self,
        task_id,
        cursor,
        window_end
    ):

        deadline = self.get_deadline(task_id)

        end = window_end

        if deadline is not None:

            end = min(end, deadline)

        if end <= cursor:

            return 0

        return int(
            (end - cursor).total_seconds() // 60
        )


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

            task_id = entry.task_id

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
    # GENERATE PROPOSED SCHEDULE
    # ========================================

    def generate(self):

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

        for window in self.provider.normal_windows:

            cursor = window.start

            while cursor < window.end:

                heap = self.build_ready_heap(

                    completed,

                    remaining

                )

                selected = self.select_task(

                    heap,

                    remaining,

                    cursor,

                    window.end

                )

                if selected is None:

                    break

                task_id, duration = selected

                end = cursor + timedelta(
                    minutes=duration
                )

                blocks.append(

                    ScheduledBlock(

                        kind="STUDY",

                        start=cursor,

                        end=end,

                        task_id=task_id

                    )

                )

                remaining[task_id] -= duration

                cursor = end


                # Unlock dependent tasks after
                # the planned prerequisite finishes.

                if remaining[task_id] == 0:

                    completed.add(task_id)


                # Recommend a break between
                # consecutive study sessions.

                break_minutes = (
                    self.pattern.break_minutes
                )

                if break_minutes > 0:

                    break_end = cursor + timedelta(
                        minutes=break_minutes
                    )

                    if break_end >= window.end:

                        break

                    next_heap = self.build_ready_heap(

                        completed,

                        remaining

                    )

                    next_task = self.select_task(

                        next_heap,

                        remaining,

                        break_end,

                        window.end

                    )

                    if next_task is None:

                        break

                    blocks.append(

                        ScheduledBlock(

                            kind="BREAK",

                            start=cursor,

                            end=break_end

                        )

                    )

                    cursor = break_end


        # ====================================
        # SUMMARISE PROPOSED SCHEDULE
        # ====================================

        total_focus = sum(

            block.minutes

            for block in blocks

            if block.kind == "STUDY"

        )

        total_breaks = sum(

            block.minutes

            for block in blocks

            if block.kind == "BREAK"

        )

        return ScheduleResult(

            blocks=tuple(blocks),

            remaining_minutes=remaining,

            planned_completed_ids=tuple(

                sorted(
                    completed - initially_completed
                )

            ),

            total_focus_minutes=total_focus,

            total_break_minutes=total_breaks

        )
