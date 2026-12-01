
class ScheduleValidator:

    @staticmethod
    def validate(result, foundation, provider):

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

        previous_end = None

        total_focus = 0

        total_breaks = 0

        for block in result.blocks:

            # Validate duration.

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

            # Prevent overlapping sessions.

            if (
                previous_end is not None
                and block.start < previous_end
            ):

                raise ValueError(
                    "Overlapping schedule blocks."
                )

            previous_end = block.end

            # Protect reserve and availability.

            inside_normal_window = any(

                window.start <= block.start

                and block.end <= window.end

                for window
                in provider.normal_windows

            )

            if not inside_normal_window:

                raise ValueError(
                    "Block is outside normal availability."
                )

            # Validate suggested breaks.

            if block.kind == "BREAK":

                if block.task_id is not None:

                    raise ValueError(
                        "Break cannot contain a task."
                    )

                if block.minutes != (
                    provider.pattern.break_minutes
                ):

                    raise ValueError(
                        "Invalid break duration."
                    )

                total_breaks += block.minutes

                continue

            if block.kind != "STUDY":

                raise ValueError(
                    "Unknown schedule block kind."
                )

            # Validate task ownership in snapshot.

            task_id = block.task_id

            if task_id not in remaining:

                raise ValueError(
                    "Unknown or completed task."
                )

            unit = units[task_id]

            parent = parents[unit.main_task_id]

            # Enforce deadlines.

            deadline = parent.deadline_at_utc

            if deadline is not None:

                deadline = provider.normalize_datetime(
                    deadline
                )

                if block.end > deadline:

                    raise ValueError(
                        "Task exceeds its deadline."
                    )

            # Enforce prerequisites.

            prerequisites = set(
                graph.get_prerequisites(task_id)
            )

            if not prerequisites.issubset(completed):

                raise ValueError(
                    "Task scheduled before prerequisites."
                )

            # Prevent over-allocation.

            if block.minutes > remaining[task_id]:

                raise ValueError(
                    "Task workload exceeded."
                )

            # Enforce splitting rules.

            if not unit.splitting_allowed:

                if block.minutes != remaining[task_id]:

                    raise ValueError(
                        "Unsplittable task was divided."
                    )

            elif block.minutes > (
                provider.pattern.focus_minutes
            ):

                raise ValueError(
                    "Study session exceeds preferred duration."
                )

            remaining[task_id] -= block.minutes

            total_focus += block.minutes

            if remaining[task_id] == 0:

                completed.add(task_id)

        # Validate result summaries.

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

        if tuple(sorted(
            completed - initially_completed
        )) != result.planned_completed_ids:

            raise ValueError(
                "Planned completion mismatch."
            )

        return True
