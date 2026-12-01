
from app.algorithms.focus_capacity import (
    FocusCapacityCalculator
)


class ContinuousScheduleValidator:

    @classmethod
    def validate(cls, result, foundation, provider):

        pattern = provider.pattern

        FocusCapacityCalculator.validate_pattern(
            pattern
        )

        units = foundation["units"]
        parents = foundation["parents"]
        graph = foundation["graph"]

        completed = set(
            foundation["completed_task_ids"]
        )

        initially_completed = completed.copy()

        remaining = {
            task_id: units[task_id].remaining_focus_minutes

            for task_id
            in foundation["pending_task_ids"]
        }

        placements = {}

        previous_end = None
        previous_study = None
        previous_window = None

        total_focus = 0
        total_breaks = 0

        # ========================================
        # VALIDATE EACH CALENDAR BLOCK
        # ========================================

        for index, block in enumerate(result.blocks):

            seconds = (
                block.end - block.start
            ).total_seconds()

            if seconds <= 0 or seconds % 60 != 0:

                raise ValueError(
                    "Invalid block duration."
                )

            if block.start < provider.now:

                raise ValueError(
                    "Schedule contains past time."
                )

            if (
                previous_end is not None
                and block.start < previous_end
            ):

                raise ValueError(
                    "Overlapping schedule blocks."
                )

            previous_end = block.end

            # Identify the containing normal window.

            window_index = next(
                (
                    i

                    for i, window in enumerate(
                        provider.normal_windows
                    )

                    if window.start <= block.start

                    and block.end <= window.end
                ),
                None
            )

            if window_index is None:

                raise ValueError(
                    "Block is outside normal availability."
                )

            # ====================================
            # VALIDATE BREAK BLOCKS
            # ====================================

            if block.kind == "BREAK":

                if block.task_id is not None:

                    raise ValueError(
                        "Break cannot contain a task."
                    )

                if block.minutes != pattern.break_minutes:

                    raise ValueError(
                        "Invalid break duration."
                    )

                total_breaks += block.minutes

                continue

            # ====================================
            # VALIDATE STUDY BLOCKS
            # ====================================

            if block.kind != "STUDY":

                raise ValueError(
                    "Unknown schedule block kind."
                )

            task_id = block.task_id

            if task_id not in remaining:

                raise ValueError(
                    "Unknown or completed task."
                )

            unit = units[task_id]

            parent = parents[unit.main_task_id]

            # Study style applies to ALL tasks.

            if block.minutes > pattern.focus_minutes:

                raise ValueError(
                    "Study session exceeds preferred duration."
                )

            # Enforce rest between study blocks
            # inside the same availability window.

            if (
                previous_study is not None
                and previous_window == window_index
            ):

                gap_seconds = (
                    block.start - previous_study.end
                ).total_seconds()

                if gap_seconds < (
                    pattern.break_minutes * 60
                ):

                    raise ValueError(
                        "Required study break is missing."
                    )

            # Enforce academic deadlines.

            deadline = parent.deadline_at_utc

            if deadline is not None:

                deadline = provider.normalize_datetime(
                    deadline
                )

                if block.end > deadline:

                    raise ValueError(
                        "Task exceeds its deadline."
                    )

            # Enforce academic dependencies.

            prerequisites = set(
                graph.get_prerequisites(task_id)
            )

            if not prerequisites.issubset(completed):

                raise ValueError(
                    "Task scheduled before prerequisites."
                )

            # Prevent excessive workload allocation.

            if block.minutes > remaining[task_id]:

                raise ValueError(
                    "Task workload exceeded."
                )

            placements.setdefault(
                task_id, []
            ).append(
                (index, window_index, block)
            )

            remaining[task_id] -= block.minutes

            total_focus += block.minutes

            if remaining[task_id] == 0:

                completed.add(task_id)

            previous_study = block
            previous_window = window_index

        # ========================================
        # VALIDATE UNSPLITTABLE TASK CONTINUITY
        # ========================================

        for task_id, entries in placements.items():

            unit = units[task_id]

            if unit.splitting_allowed:

                continue

            if remaining[task_id] != 0:

                raise ValueError(
                    "Unsplittable task is partially allocated."
                )

            windows = {
                entry[1]
                for entry in entries
            }

            if len(windows) != 1:

                raise ValueError(
                    "Unsplittable task crosses availability windows."
                )

            # Only recommended breaks may occur
            # between consecutive parts of this task.

            for first, second in zip(
                entries,
                entries[1:]
            ):

                first_index, _, first_block = first

                second_index, _, second_block = second

                intervening = result.blocks[
                    first_index + 1:second_index
                ]

                if pattern.break_minutes > 0:

                    if (
                        len(intervening) != 1
                        or intervening[0].kind != "BREAK"
                        or intervening[0].start != first_block.end
                        or intervening[0].end != second_block.start
                    ):

                        raise ValueError(
                            "Unsplittable task continuity violated."
                        )

                else:

                    if (
                        intervening
                        or first_block.end != second_block.start
                    ):

                        raise ValueError(
                            "Unsplittable task continuity violated."
                        )

                if first_block.minutes != pattern.focus_minutes:

                    raise ValueError(
                        "Premature study block interruption."
                    )

        # ========================================
        # VALIDATE RESULT SUMMARIES
        # ========================================

        if remaining != result.remaining_minutes:

            raise ValueError(
                "Remaining workload mismatch."
            )

        if total_focus != result.total_focus_minutes:

            raise ValueError(
                "Focus total mismatch."
            )

        if total_breaks != result.total_break_minutes:

            raise ValueError(
                "Break total mismatch."
            )

        expected_completed = tuple(
            sorted(completed - initially_completed)
        )

        if expected_completed != result.planned_completed_ids:

            raise ValueError(
                "Planned completion mismatch."
            )

        return True
