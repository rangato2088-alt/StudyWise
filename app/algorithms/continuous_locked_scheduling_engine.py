
from datetime import timedelta
from copy import copy

from app.algorithms.interval_avl_tree import (
    IntervalAVLTree
)

from app.algorithms.continuous_scheduling_engine import (
    ContinuousSchedulingEngine
)

from app.algorithms.continuous_schedule_validator import (
    ContinuousScheduleValidator
)

from app.algorithms.scheduling_engine import (
    ScheduledBlock,
    ScheduleResult
)

from app.services.focus_capacity_service import (
    CapacityWindow
)


class ContinuousLockedSchedulingEngine(
    ContinuousSchedulingEngine
):

    def __init__(
        self,
        foundation,
        capacity_provider,
        locked_blocks=(),
        strategy="DYNAMIC_PRIORITY"
    ):

        super().__init__(
            foundation,
            capacity_provider,
            strategy
        )

        self.locked_blocks = tuple(
            sorted(
                locked_blocks,
                key=lambda block: block.start
            )
        )

        self.interval_index = IntervalAVLTree()

        self.reserved_workload = {}

        self.validate_locked_blocks()

    # ========================================
    # VALIDATE EXISTING LOCKED SESSIONS
    # ========================================

    def validate_locked_blocks(self):

        pending = set(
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

            inside = any(

                window.start <= block.start

                and block.end <= window.end

                for window
                in self.provider.normal_windows

            )

            if not inside:

                raise ValueError(
                    "Locked block is outside normal availability."
                )

            if block.kind == "STUDY":

                task_id = block.task_id

                if task_id not in pending:

                    raise ValueError(
                        "Invalid locked task."
                    )

                if block.minutes > self.pattern.focus_minutes:

                    raise ValueError(
                        "Locked session violates the study style."
                    )

                deadline = self.get_deadline(task_id)

                if (
                    deadline is not None
                    and block.end > deadline
                ):

                    raise ValueError(
                        "Locked session exceeds deadline."
                    )

                reserved = (
                    self.reserved_workload.get(task_id, 0)
                    + block.minutes
                )

                if reserved > (
                    self.units[task_id].remaining_focus_minutes
                ):

                    raise ValueError(
                        "Locked workload exceeds remaining work."
                    )

                self.reserved_workload[task_id] = reserved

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

        # Protect unsplittable task continuity.
        # Partial locks require explicit review.

        for task_id, reserved in (
            self.reserved_workload.items()
        ):

            unit = self.units[task_id]

            if (
                not unit.splitting_allowed
                and reserved != unit.remaining_focus_minutes
            ):

                raise ValueError(
                    "Partial locks on an unsplittable task "
                    "require review."
                )

    # ========================================
    # FIND FREE WINDOWS AROUND LOCKED SESSIONS
    # ========================================

    def get_free_windows(self):

        windows = []

        rest = timedelta(
            minutes=self.pattern.break_minutes
        )

        for window in self.provider.normal_windows:

            gaps = self.interval_index.free_intervals(
                window.start,
                window.end
            )

            for start, end in gaps:

                for block in self.locked_blocks:

                    if block.kind != "STUDY":
                        continue

                    if block.end == start:
                        start += rest

                    if block.start == end:
                        end -= rest

                if start < end:

                    windows.append(
                        CapacityWindow(
                            start,
                            end,
                            "NORMAL"
                        )
                    )

        return windows

    # ========================================
    # PROCESS LOCKED BLOCKS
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
                    "Locked session has unfinished prerequisites."
                )

            if block.minutes > remaining[task_id]:

                raise ValueError(
                    "Locked workload exceeded."
                )

            remaining[task_id] -= block.minutes

            reserved[task_id] -= block.minutes

            if remaining[task_id] == 0:

                completed.add(task_id)

        blocks.append(block)

    # ========================================
    # GENERATE CORRECTED LOCKED SCHEDULE
    # ========================================

    def generate(self):

        if not self.locked_blocks:

            return super().generate()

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

        reserved = self.reserved_workload.copy()

        original_provider = self.provider

        free_windows = self.get_free_windows()

        # Use only unlocked windows during allocation.
        # Preserve the original provider for validation.

        working_provider = copy(original_provider)

        working_provider.normal_windows = free_windows

        working_provider._cache = {}

        events = []

        for index, window in enumerate(free_windows):

            events.append(
                (window.start, index, None)
            )

        for block in self.locked_blocks:

            events.append(
                (block.start, None, block)
            )

        events.sort(
            key=lambda event: event[0]
        )

        blocks = []

        try:

            self.provider = working_provider

            for start, index, locked_block in events:

                if locked_block is not None:

                    self.process_locked_block(
                        locked_block,
                        completed,
                        remaining,
                        reserved,
                        blocks
                    )

                    continue

                window = free_windows[index]

                cursor = start

                while cursor < window.end:

                    available_work = {

                        task_id: minutes
                        - reserved.get(task_id, 0)

                        for task_id, minutes
                        in remaining.items()

                    }

                    selected = self.select_placement(
                        completed,
                        available_work,
                        cursor,
                        index
                    )

                    if selected is None:
                        break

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

                    available_work = {

                        task_id: minutes
                        - reserved.get(task_id, 0)

                        for task_id, minutes
                        in remaining.items()

                    }

                    next_task = self.select_placement(
                        completed,
                        available_work,
                        break_end,
                        index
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

        finally:

            self.provider = original_provider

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

        # Confirm every locked session survives.

        for block in self.locked_blocks:

            if block not in result.blocks:

                raise ValueError(
                    "Locked session was not preserved."
                )

        # Final calendar conflict verification.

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
