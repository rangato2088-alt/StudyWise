from dataclasses import replace

from app.algorithms.deadline_risk_analyzer import (
    DeadlineRiskAnalyzer
)

from app.algorithms.focus_capacity import (
    FocusCapacityCalculator
)


class ContinuousDeadlineRiskAnalyzer(
    DeadlineRiskAnalyzer
):

    def analyze_task(self, task_id):

        risk = super().analyze_task(task_id)

        unit = self.units[task_id]

        if risk.warning_level in (
            "ON_TRACK",
            "OVERDUE"
        ):

            return risk

        if unit.splitting_allowed:

            return risk

        if self.get_blocking_prerequisites(
            task_id,
            risk.deadline
        ):

            return risk

        # Calculate the full continuous duration,
        # including recommended study breaks.

        required_duration = (
            FocusCapacityCalculator
            .required_continuous_minutes(

                risk.required_minutes,

                self.provider.pattern

            )
        )

        longest_slot = (
            self.longest_continuous_slot(
                risk.deadline
            )
        )

        if required_duration > longest_slot:

            return replace(

                risk,

                warning_level="AT_RISK",

                reason=(
                    f"No sufficiently long continuous "
                    f"study slot was found. "
                    f"This task requires "
                    f"{required_duration} minutes "
                    f"including recommended breaks, "
                    f"but the longest unlocked slot "
                    f"is {longest_slot} minutes."
                ),

                recommended_action=(
                    "Add a longer available interval "
                    "or enable task splitting if suitable."
                )

            )

        return risk