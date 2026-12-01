
from dataclasses import dataclass


@dataclass(frozen=True)
class RecoveryWorkloadResult:

    task_id: int
    remaining_minutes: int
    retained_minutes: int
    unallocated_minutes: int
    excess_minutes: int
    requires_rearrangement: bool


class RecoveryWorkload:

    @staticmethod
    def validate_minutes(value):

        if (
            type(value) is not int
            or value < 0
        ):

            raise ValueError(
                "Workload must be a non-negative integer."
            )

    @classmethod
    def calculate(
        cls,
        task_id,
        remaining_minutes,
        retained_minutes,
        splitting_allowed=True
    ):

        cls.validate_minutes(
            remaining_minutes
        )

        cls.validate_minutes(
            retained_minutes
        )

        unallocated = max(
            0,
            remaining_minutes - retained_minutes
        )

        excess = max(
            0,
            retained_minutes - remaining_minutes
        )

        partial_unsplittable = (

            not splitting_allowed

            and 0 < retained_minutes < remaining_minutes

        )

        return RecoveryWorkloadResult(

            task_id=task_id,

            remaining_minutes=remaining_minutes,

            retained_minutes=retained_minutes,

            unallocated_minutes=unallocated,

            excess_minutes=excess,

            requires_rearrangement=(
                excess > 0
                or partial_unsplittable
            )

        )

    @classmethod
    def calculate_all(
        cls,
        tasks,
        retained_by_task
    ):

        results = []

        seen = set()

        for task in tasks:

            task_id = task["task_id"]

            if task_id in seen:

                raise ValueError(
                    "Duplicate academic task."
                )

            seen.add(task_id)

            results.append(

                cls.calculate(

                    task_id=task_id,

                    remaining_minutes=task[
                        "remaining_focus_minutes"
                    ],

                    retained_minutes=retained_by_task.get(
                        task_id, 0
                    ),

                    splitting_allowed=task[
                        "splitting_allowed"
                    ]

                )

            )

        return results
