
from dataclasses import dataclass

from app.algorithms.study_timer import StudyTimer


@dataclass(frozen=True)
class ReminderStatus:

    focus_cycle_seconds: float

    current_break_seconds: float

    focus_remaining_seconds: float | None

    break_remaining_seconds: float | None

    focus_reminder_due: bool

    break_reminder_due: bool

    cycle_id: int


class BreakReminder:

    @classmethod
    def calculate(cls, events, pattern, now=None):

        events = list(events)

        result = StudyTimer.calculate(
            events,
            now=now
        )

        focus_baseline = 0.0
        break_baseline = 0.0
        cycle_id = 0

        for index in range(
            len(events) - 1,
            -1,
            -1
        ):

            event = events[index]

            if event.kind == "END_BREAK":

                previous = StudyTimer.calculate(
                    events[:index + 1],
                    now=event.occurred_at
                )

                focus_baseline = previous.study_seconds

                cycle_id = index + 1

                break

        if result.state == "ON_BREAK":

            for index in range(
                len(events) - 1,
                -1,
                -1
            ):

                event = events[index]

                if event.kind == "START_BREAK":

                    previous = StudyTimer.calculate(
                        events[:index + 1],
                        now=event.occurred_at
                    )

                    break_baseline = previous.break_seconds

                    break

        focus_cycle = max(
            0.0,
            result.study_seconds - focus_baseline
        )

        current_break = 0.0

        if result.state == "ON_BREAK":

            current_break = max(
                0.0,
                result.break_seconds - break_baseline
            )

        focus_remaining = None
        break_remaining = None

        focus_due = False
        break_due = False

        if pattern is not None:

            focus_limit = pattern.focus_minutes * 60

            break_limit = pattern.break_minutes * 60

            focus_remaining = max(
                0.0,
                focus_limit - focus_cycle
            )

            if result.state == "ON_BREAK":

                break_remaining = max(
                    0.0,
                    break_limit - current_break
                )

            focus_due = (
                result.state == "STUDYING"
                and focus_cycle >= focus_limit
            )

            break_due = (
                result.state == "ON_BREAK"
                and current_break >= break_limit
            )

        return ReminderStatus(

            focus_cycle_seconds=focus_cycle,

            current_break_seconds=current_break,

            focus_remaining_seconds=focus_remaining,

            break_remaining_seconds=break_remaining,

            focus_reminder_due=focus_due,

            break_reminder_due=break_due,

            cycle_id=cycle_id

        )
