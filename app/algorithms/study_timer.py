
from dataclasses import dataclass

from datetime import datetime, timezone


@dataclass(frozen=True)
class TimerEvent:

    kind: str

    occurred_at: datetime


@dataclass(frozen=True)
class TimerResult:

    state: str

    study_seconds: float

    break_seconds: float

    paused_seconds: float

    @property
    def study_minutes(self):

        return int(self.study_seconds // 60)

    @property
    def break_minutes(self):

        return int(self.break_seconds // 60)

    @property
    def paused_minutes(self):

        return int(self.paused_seconds // 60)


class StudyTimer:

    TRANSITIONS = {

        "NOT_STARTED": {
            "START": "STUDYING"
        },

        "STUDYING": {
            "PAUSE": "PAUSED",
            "START_BREAK": "ON_BREAK",
            "STOP": "STOPPED"
        },

        "PAUSED": {
            "RESUME": "STUDYING",
            "STOP": "STOPPED"
        },

        "ON_BREAK": {
            "END_BREAK": "STUDYING",
            "STOP": "STOPPED"
        },

        "STOPPED": {}

    }

    # ========================================
    # NORMALIZE TIMESTAMPS
    # ========================================

    @staticmethod
    def normalize_datetime(value):

        if not isinstance(value, datetime):

            raise ValueError(
                "Invalid timer timestamp."
            )

        if value.tzinfo is not None:

            return value.astimezone(
                timezone.utc
            ).replace(tzinfo=None)

        return value

    # ========================================
    # VALIDATE STATE TRANSITIONS
    # ========================================

    @classmethod
    def next_state(cls, state, event_kind):

        transitions = cls.TRANSITIONS.get(
            state,
            {}
        )

        if event_kind not in transitions:

            raise ValueError(
                f"Invalid timer transition: "
                f"{state} -> {event_kind}"
            )

        return transitions[event_kind]

    # ========================================
    # CALCULATE ACTUAL TIME
    # ========================================

    @classmethod
    def calculate(cls, events, now=None):

        if now is None:

            now = datetime.now(timezone.utc)

        now = cls.normalize_datetime(now)

        state = "NOT_STARTED"

        totals = {
            "STUDYING": 0.0,
            "ON_BREAK": 0.0,
            "PAUSED": 0.0
        }

        previous_at = None

        for event in events:

            if not isinstance(event, TimerEvent):

                raise ValueError(
                    "Invalid timer event."
                )

            occurred_at = cls.normalize_datetime(
                event.occurred_at
            )

            if occurred_at > now:

                raise ValueError(
                    "Timer event is in the future."
                )

            if (
                previous_at is not None
                and occurred_at < previous_at
            ):

                raise ValueError(
                    "Timer events are out of order."
                )

            new_state = cls.next_state(
                state,
                event.kind
            )

            if (
                previous_at is not None
                and state in totals
            ):

                elapsed = (
                    occurred_at - previous_at
                ).total_seconds()

                totals[state] += elapsed

            state = new_state

            previous_at = occurred_at

        # Include elapsed time for an open timer.
        # A stopped timer cannot accumulate time.

        if (
            previous_at is not None
            and state in totals
        ):

            elapsed = (
                now - previous_at
            ).total_seconds()

            totals[state] += elapsed

        return TimerResult(

            state=state,

            study_seconds=totals["STUDYING"],

            break_seconds=totals["ON_BREAK"],

            paused_seconds=totals["PAUSED"]

        )
