from app.algorithms.schedule_repair import (
    ScheduleRepair
)

from app.algorithms.continuous_locked_scheduling_engine import (
    ContinuousLockedSchedulingEngine
)

from app.algorithms.continuous_schedule_validator import (
    ContinuousScheduleValidator
)


class ContinuousScheduleRepair(ScheduleRepair):

    def generate_candidate(self, strategy):

        engine = ContinuousLockedSchedulingEngine(

            foundation=self.foundation,

            capacity_provider=self.provider,

            locked_blocks=self.locked_blocks,

            strategy=strategy

        )

        result = engine.generate()

        ContinuousScheduleValidator.validate(

            result,

            self.foundation,

            self.provider

        )

        return result

    # Prefer less fragmented schedules when
    # the main scheduling quality criteria tie.

    def quality(self, result):

        base_quality = super().quality(result)

        last_placement = {}

        placement_counts = {}

        previous_study = None

        for block in result.blocks:

            if block.kind != "STUDY":

                continue

            task_id = block.task_id

            previous = last_placement.get(task_id)

            continuous = (

                previous is not None

                and previous_study is not None

                and previous_study.task_id == task_id

                and (
                    block.start - previous.end
                ).total_seconds()
                == self.provider.pattern.break_minutes * 60

                and any(

                    window.start <= previous.start

                    and block.end <= window.end

                    for window
                    in self.provider.normal_windows

                )

            )

            if not continuous:

                placement_counts[task_id] = (
                    placement_counts.get(task_id, 0)
                    + 1
                )

            last_placement[task_id] = block

            previous_study = block

        fragmentation = sum(

            max(0, count - 1)

            for count in placement_counts.values()

        )

        return (

            *base_quality[:-1],

            fragmentation,

            base_quality[-1]

        )