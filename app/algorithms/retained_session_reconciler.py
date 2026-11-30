
from dataclasses import dataclass
from copy import copy

from app.algorithms.scheduling_engine import (
    ScheduleResult
)

from app.algorithms.continuous_schedule_validator import (
    ContinuousScheduleValidator
)

from app.services.focus_capacity_service import (
    CapacityWindow
)


@dataclass(frozen=True)
class RetainedSessionResult:

    retained: tuple

    released: tuple

    conflicts: tuple

    retained_focus_minutes: int

    released_focus_minutes: int

    can_continue: bool


class RetainedSessionReconciler:

    def __init__(
        self,
        foundation,
        capacity_provider
    ):

        self.foundation = foundation
        self.provider = capacity_provider

    def get_validation_provider(self):

        provider = copy(self.provider)

        # Permit validation of existing normal
        # and reserve bookings without merging
        # their original capacity boundaries.

        provider.normal_windows = sorted(

            [
                CapacityWindow(
                    window.start,
                    window.end,
                    "NORMAL"
                )

                for window in [

                    *self.provider.normal_windows,

                    *self.provider.reserve_windows

                ]
            ],

            key=lambda window: window.start

        )

        provider._cache = {}

        return provider

    def validate_item(self, item):

        block = item["block"]

        if item.get("has_activity"):

            raise ValueError(
                "Session already has recorded activity."
            )

        if block.start < self.provider.now:

            raise ValueError(
                "Session is historical."
            )

        windows = {

            "NORMAL": self.provider.normal_windows,

            "RESERVE": self.provider.reserve_windows

        }

        kind = item["capacity_kind"]

        if kind not in windows:

            raise ValueError(
                "Invalid capacity provenance."
            )

        if not any(

            window.start <= block.start

            and block.end <= window.end

            for window in windows[kind]

        ):

            raise ValueError(
                "Original capacity is no longer available."
            )

        seconds = (
            block.end - block.start
        ).total_seconds()

        if seconds <= 0 or seconds % 60:

            raise ValueError(
                "Invalid session duration."
            )

        if block.kind == "BREAK":

            if (

                block.task_id is not None

                or block.minutes
                != self.provider.pattern.break_minutes

            ):

                raise ValueError(
                    "Invalid recommended break."
                )

            return

        if block.kind != "STUDY":

            raise ValueError(
                "Invalid retained session kind."
            )

        if block.task_id not in self.foundation[
            "pending_task_ids"
        ]:

            raise ValueError(
                "Task is completed or unavailable."
            )

        if block.minutes > (
            self.provider.pattern.focus_minutes
        ):

            raise ValueError(
                "Session exceeds current study style."
            )

        unit = self.foundation["units"][
            block.task_id
        ]

        parent = self.foundation["parents"][
            unit.main_task_id
        ]

        deadline = parent.deadline_at_utc

        if deadline is not None:

            deadline = self.provider.normalize_datetime(
                deadline
            )

            if block.end > deadline:

                raise ValueError(
                    "Session exceeds current deadline."
                )

    def validate_candidate(self, items):

        blocks = tuple(

            sorted(

                [
                    item["block"]
                    for item in items
                ],

                key=lambda block: block.start

            )

        )

        remaining = {

            task_id: self.foundation["units"][
                task_id
            ].remaining_focus_minutes

            for task_id in self.foundation[
                "pending_task_ids"
            ]

        }

        for block in blocks:

            if block.kind == "STUDY":

                remaining[block.task_id] -= (
                    block.minutes
                )

        if any(

            minutes < 0
            for minutes in remaining.values()

        ):

            raise ValueError(
                "Retained workload exceeds remaining work."
            )

        result = ScheduleResult(

            blocks=blocks,

            remaining_minutes=remaining,

            planned_completed_ids=tuple(

                sorted(

                    task_id

                    for task_id, minutes
                    in remaining.items()

                    if minutes == 0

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

            self.get_validation_provider()

        )

        return result

    @staticmethod
    def focus_minutes(items):

        return sum(

            item["block"].minutes

            for item in items

            if item["block"].kind == "STUDY"

        )

    def reconcile(self, items):

        items = sorted(

            items,

            key=lambda item: (
                item["block"].start,
                item["approved_block_id"]
            )

        )

        ids = [

            item["approved_block_id"]

            for item in items

        ]

        if len(ids) != len(set(ids)):

            raise ValueError(
                "Duplicate approved calendar block."
            )

        retained = []
        released = []
        conflicts = []
        valid = []

        def reject(item, reason):

            record = {

                **item,

                "reconciliation_reason": reason

            }

            if item["is_locked"]:

                conflicts.append(record)

            else:

                released.append(record)

        # Stage 1: Individual validation.

        for item in items:

            try:

                self.validate_item(item)

                valid.append(item)

            except ValueError as error:

                reject(item, str(error))

        # Stage 2: Group academic sessions.
        # A task is retained as a complete group.

        groups = {}

        breaks = [

            item

            for item in valid

            if item["block"].kind == "BREAK"

        ]

        for item in valid:

            block = item["block"]

            if block.kind == "STUDY":

                groups.setdefault(

                    block.task_id, []

                ).append(item)

        remaining_groups = list(groups.values())

        # Prefer groups containing student locks.
        # Retry other groups when prerequisites
        # become fully represented.

        remaining_groups.sort(

            key=lambda group: (

                not any(
                    item["is_locked"]
                    for item in group
                ),

                group[0]["block"].start

            )

        )

        retained_study = []

        def with_breaks(studies):

            ordered = sorted(

                studies,

                key=lambda item: item["block"].start

            )

            selected_breaks = []

            for first, second in zip(

                ordered,

                ordered[1:]

            ):

                for item in breaks:

                    block = item["block"]

                    if (

                        first["block"].end
                        == block.start

                        and block.end
                        == second["block"].start

                    ):

                        selected_breaks.append(item)

                        break

            return [

                *ordered,

                *selected_breaks

            ]

        errors = {}

        while remaining_groups:

            progress = False

            for group in list(remaining_groups):

                candidate = [

                    *retained_study,

                    *group

                ]

                try:

                    self.validate_candidate(

                        with_breaks(candidate)

                    )

                except ValueError as error:

                    errors[
                        group[0]["block"].task_id
                    ] = str(error)

                    continue

                retained_study.extend(group)

                remaining_groups.remove(group)

                progress = True

            if not progress:

                break

        # Remaining groups require rearrangement
        # or explicit resolution of student locks.

        for group in remaining_groups:

            reason = errors.get(

                group[0]["block"].task_id,

                "Session requires rearrangement."

            )

            for item in group:

                reject(item, reason)

        retained = with_breaks(
            retained_study
        )

        retained_ids = {

            item["approved_block_id"]

            for item in retained

        }

        # Remove obsolete or orphaned breaks.

        for item in breaks:

            if item["approved_block_id"] not in retained_ids:

                reject(

                    item,

                    "Break is no longer associated "
                    "with retained study sessions."

                )

        retained.sort(

            key=lambda item: item["block"].start

        )

        self.validate_candidate(retained)

        return RetainedSessionResult(

            retained=tuple(retained),

            released=tuple(released),

            conflicts=tuple(conflicts),

            retained_focus_minutes=(
                self.focus_minutes(retained)
            ),

            released_focus_minutes=(
                self.focus_minutes(released)
            ),

            can_continue=not conflicts

        )
