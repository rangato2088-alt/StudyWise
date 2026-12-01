
from dataclasses import dataclass

from app.algorithms.interval_avl_tree import (
    IntervalAVLTree
)


@dataclass(frozen=True)
class DeadlineRisk:

    task_id: int
    deadline: object

    required_minutes: int

    scheduled_minutes: int

    shortfall_minutes: int

    warning_level: str

    reason: str

    recommended_action: str


class DeadlineRiskAnalyzer:

    def __init__(
        self,
        foundation,
        capacity_provider,
        schedule,
        locked_blocks=()
    ):

        self.foundation = foundation

        self.provider = capacity_provider

        self.schedule = schedule

        self.graph = foundation["graph"]

        self.units = foundation["units"]

        self.parents = foundation["parents"]

        self.locked_blocks = tuple(
            locked_blocks
        )

        self.locked_index = IntervalAVLTree()

        for index, block in enumerate(
            self.locked_blocks,
            start=1
        ):

            self.locked_index.insert(

                index,

                block.start,

                block.end,

                locked=True

            )


    # ========================================
    # GET ORIGINAL DEADLINE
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
    # CALCULATE SCHEDULED FOCUS
    # ========================================

    def get_scheduled_minutes(
        self,
        task_id,
        deadline=None
    ):

        total = 0

        for block in self.schedule.blocks:

            if block.kind != "STUDY":

                continue

            if block.task_id != task_id:

                continue

            if (
                deadline is not None
                and block.end > deadline
            ):

                continue

            total += block.minutes

        return total


    # ========================================
    # CHECK PREREQUISITE COMPLETION
    # ========================================

    def get_blocking_prerequisites(
        self,
        task_id,
        deadline=None
    ):

        initially_completed = set(

            self.foundation["completed_task_ids"]

        )

        blocked = []

        for prerequisite in (
            self.graph.get_all_prerequisites(
                task_id
            )
        ):

            if prerequisite in initially_completed:

                continue

            required = self.units[
                prerequisite
            ].remaining_focus_minutes

            scheduled = self.get_scheduled_minutes(

                prerequisite,

                deadline

            )

            if scheduled < required:

                blocked.append(prerequisite)

        return blocked


    # ========================================
    # MAXIMUM CONTINUOUS AVAILABLE SLOT
    # ========================================

    def longest_continuous_slot(
        self,
        deadline=None
    ):

        longest = 0

        for window in self.provider.normal_windows:

            end = window.end

            if deadline is not None:

                end = min(end, deadline)

            if end <= window.start:

                continue

            gaps = self.locked_index.free_intervals(

                window.start,

                end

            )

            for start, finish in gaps:

                minutes = int(

                    (finish - start)
                    .total_seconds() // 60

                )

                longest = max(
                    longest,
                    minutes
                )

        return longest


    # ========================================
    # ANALYZE INDIVIDUAL TASK
    # ========================================

    def analyze_task(self, task_id):

        unit = self.units[task_id]

        deadline = self.get_deadline(task_id)

        required = unit.remaining_focus_minutes

        scheduled = self.get_scheduled_minutes(

            task_id,

            deadline

        )

        shortfall = max(
            0,
            required - scheduled
        )

        def result(level, reason, action):

            return DeadlineRisk(

                task_id=task_id,

                deadline=deadline,

                required_minutes=required,

                scheduled_minutes=scheduled,

                shortfall_minutes=shortfall,

                warning_level=level,

                reason=reason,

                recommended_action=action

            )


        # OVERDUE WORK

        if (
            deadline is not None
            and deadline < self.provider.now
        ):

            return result(

                "OVERDUE",

                "The original deadline has passed.",

                "Review the overdue task and approve "
                "an explicitly labelled late plan."

            )


        # FULLY SCHEDULED WORK

        if shortfall == 0:

            return result(

                "ON_TRACK",

                "All remaining work is scheduled.",

                "Follow the proposed study sessions."

            )


        # PREREQUISITE DELAY

        blocking = self.get_blocking_prerequisites(

            task_id,

            deadline

        )

        if blocking:

            return result(

                "AT_RISK",

                "Prerequisite work is not fully scheduled.",

                "Prioritise unfinished prerequisite tasks."

            )


        # CONTINUOUS SLOT SHORTAGE

        if not unit.splitting_allowed:

            longest_slot = (
                self.longest_continuous_slot(
                    deadline
                )
            )

            if required > longest_slot:

                return result(

                    "AT_RISK",

                    "No sufficiently long continuous "
                    "unlocked study slot was found.",

                    "Add a longer available interval or "
                    "review the task splitting preference."

                )


        # ABSOLUTE AVAILABLE TIME SHORTAGE

        available_minutes = sum(

            self.provider.minutes_before_deadline(

                self.provider.normal_windows,

                deadline

            )

        )

        if required > available_minutes:

            return result(

                "AT_RISK",

                "Insufficient normal available time.",

                "Review availability, workload estimates "
                "or the scheduling percentage."

            )


        # UNRESOLVED HEURISTIC SEARCH

        return result(

            "UNRESOLVED",

            "The current scheduling search could not "
            "allocate all remaining work.",

            "Review competing tasks, locks, availability "
            "and possible alternative placements."

        )


    # ========================================
    # ANALYZE ALL UNFINISHED TASKS
    # ========================================

    def analyze(self):

        pending = self.foundation[
            "pending_task_ids"
        ]

        results = [

            self.analyze_task(task_id)

            for task_id in pending

        ]

        severity = {

            "OVERDUE": 0,

            "AT_RISK": 1,

            "UNRESOLVED": 2,

            "ON_TRACK": 3

        }

        return sorted(

            results,

            key=lambda item: (

                severity[item.warning_level],

                item.deadline is None,

                item.deadline,

                item.task_id

            )

        )
