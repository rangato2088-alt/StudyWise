
from datetime import timedelta

from app.algorithms.interval_avl_tree import (
    IntervalAVLTree
)

from app.algorithms.advanced_scheduling_engine import (
    AdvancedSchedulingEngine
)

from app.algorithms.scheduling_engine import (
    ScheduledBlock,
    ScheduleResult
)

from app.algorithms.schedule_validator import (
    ScheduleValidator
)


class LockedSchedulingEngine(AdvancedSchedulingEngine):

    def __init__(
        self,
        foundation,
        capacity_provider,
        locked_blocks=()
    ):

        super().__init__(
            foundation,
            capacity_provider
        )

        self.locked_blocks = tuple(
            sorted(
                locked_blocks,
                key=lambda block: block.start
            )
        )

        self.interval_index = IntervalAVLTree()

        self.validate_locked_blocks()

    # ========================================
    # VALIDATE AND INDEX LOCKED BLOCKS
    # ========================================

    def validate_locked_blocks(self):

        reserved = {}

        pending_ids = set(
            self.foundation["pending_task_ids"]
        )

        for index, block in enumerate(
            self.locked_blocks,
            start=1
        ):

            seconds = (
                block.end - block.start
            ).total_seconds()

            if seconds <= 0 or seconds % 60 != 0:

                raise ValueError(
                    "Invalid locked block duration."
                )

            if block.start < self.provider.now:

                raise ValueError(
                    "Locked block is in the past."
                )

            inside_window = any(

                window.start <= block.start

                and block.end <= window.end

                for window
                in self.provider.normal_windows

            )

            if not inside_window:

                raise ValueError(
                    "Locked block is outside normal availability."
                )

            if block.kind == "STUDY":

                task_id = block.task_id

                if task_id not in pending_ids:

                    raise ValueError(
                        "Invalid locked task."
                    )

                unit = self.units[task_id]

                deadline = self.get_deadline(task_id)

                if (
                    deadline is not None
                    and block.end > deadline
                ):

                    raise ValueError(
                        "Locked block exceeds deadline."
                    )

                if not unit.splitting_allowed:

                    if block.minutes != (
                        unit.remaining_focus_minutes
                    ):

                        raise ValueError(
                            "Locked unsplittable task was divided."
                        )

                elif block.minutes > (
                    self.pattern.focus_minutes
                ):

                    raise ValueError(
                        "Locked study duration exceeds study style."
                    )

                reserved[task_id] = (

                    reserved.get(task_id, 0)

                    + block.minutes

                )

                if reserved[task_id] > (
                    unit.remaining_focus_minutes
                ):

                    raise ValueError(
                        "Locked workload exceeds remaining work."
                    )

            elif block.kind == "BREAK":

                if (
                    block.task_id is not None
                    or block.minutes
                    != self.pattern.break_minutes
                ):

                    raise ValueError(
                        "Invalid locked break."
                    )

            else:

                raise ValueError(
                    "Invalid locked block kind."
                )

            self.interval_index.insert(

                interval_id=index,

                start=block.start,

                end=block.end,

                locked=True

            )

        self.reserved_workload = reserved

    # ========================================
    # FIND FREE STUDY INTERVALS
    # ========================================

    def get_free_windows(self):

        windows = []

        for window in self.provider.normal_windows:

            gaps = self.interval_index.free_intervals(

                window.start,

                window.end

            )

            for start, end in gaps:

                windows.append((start, end))

        return windows

    # ========================================
    # RESPECT SUGGESTED BREAKS NEAR LOCKS
    # ========================================

    def prepare_free_window(self, start, end):

        rest = timedelta(
            minutes=self.pattern.break_minutes
        )

        for block in self.locked_blocks:

            if block.kind != "STUDY":

                continue

            if block.end == start:

                start += rest

            if block.start == end:

                end -= rest

        return start, end

    # ========================================
    # ALLOCATE WORK IN A FREE WINDOW
    # ========================================

    def allocate_free_window(
        self,
        start,
        end,
        completed,
        remaining,
        reserved,
        blocks
    ):

        cursor = start

        while cursor < end:

            available_work = {

                task_id: minutes - reserved.get(
                    task_id, 0
                )

                for task_id, minutes
                in remaining.items()

            }

            selected = self.select_at_time(

                completed,

                available_work,

                cursor,

                end

            )

            if selected is None:

                break

            task_id, duration = selected

            finish = cursor + timedelta(
                minutes=duration
            )

            blocks.append(

                ScheduledBlock(

                    "STUDY",

                    cursor,

                    finish,

                    task_id

                )

            )

            remaining[task_id] -= duration

            if remaining[task_id] == 0:

                completed.add(task_id)

            cursor = finish

            break_end = cursor + timedelta(

                minutes=self.pattern.break_minutes

            )

            if break_end >= end:

                break

            available_work = {

                task_id: minutes - reserved.get(
                    task_id, 0
                )

                for task_id, minutes
                in remaining.items()

            }

            next_task = self.select_at_time(

                completed,

                available_work,

                break_end,

                end

            )

            if next_task is None:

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

    # ========================================
    # PROCESS A LOCKED SESSION
    # ========================================

    def process_locked_block(
        self,
        block,
        completed,
        remaining,
        reserved,
        blocks
    ):

        if block.kind == "STUDY":

            task_id = block.task_id

            prerequisites = set(
                self.graph.get_prerequisites(task_id)
            )

            if not prerequisites.issubset(completed):

                raise ValueError(
                    "Locked session has unfinished "
                    "prerequisites at its scheduled time."
                )

            if block.minutes > remaining[task_id]:

                raise ValueError(
                    "Locked session exceeds remaining workload."
                )

            remaining[task_id] -= block.minutes

            reserved[task_id] -= block.minutes

            if remaining[task_id] == 0:

                completed.add(task_id)

        blocks.append(block)

    # ========================================
    # GENERATE SCHEDULE WHILE PRESERVING LOCKS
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

            task_id: self.units[task_id]
            .remaining_focus_minutes

            for task_id
            in self.foundation["pending_task_ids"]

        }

        reserved = self.reserved_workload.copy()

        events = []

        for start, end in self.get_free_windows():

            start, end = self.prepare_free_window(
                start,
                end
            )

            if start < end:

                events.append(
                    (start, end, None)
                )

        for block in self.locked_blocks:

            events.append(

                (
                    block.start,
                    block.end,
                    block
                )

            )

        events.sort(
            key=lambda event: event[0]
        )

        blocks = []

        for start, end, locked_block in events:

            if locked_block is not None:

                self.process_locked_block(

                    locked_block,

                    completed,

                    remaining,

                    reserved,

                    blocks

                )

            else:

                self.allocate_free_window(

                    start,

                    end,

                    completed,

                    remaining,

                    reserved,

                    blocks

                )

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

        # Verify that every locked block survives.

        for block in self.locked_blocks:

            if block not in result.blocks:

                raise ValueError(
                    "Locked session was not preserved."
                )

        # Final conflict check using Interval AVL.

        final_index = IntervalAVLTree()

        for index, block in enumerate(
            result.blocks,
            start=1
        ):

            final_index.insert(

                interval_id=index,

                start=block.start,

                end=block.end,

                locked=block in self.locked_blocks

            )

        return result
