
from dataclasses import dataclass
from datetime import datetime, timezone

from app.algorithms.study_timer import StudyTimer


@dataclass(frozen=True)
class RecoveryStatus:

    requires_review: bool
    timer_state: str
    current_state_seconds: float
    reasons: tuple[str, ...]


class TimerRecovery:

    LIMITS = {
        "STUDYING": 4 * 3600,
        "PAUSED": 2 * 3600,
        "ON_BREAK": 2 * 3600
    }

    @classmethod
    def evaluate(cls, events, now=None):

        events = list(events)

        if now is None:
            now = datetime.now(timezone.utc)

        now = StudyTimer.normalize_datetime(now)

        result = StudyTimer.calculate(
            events,
            now=now
        )

        state = "NOT_STARTED"
        previous_at = None
        reasons = []

        def inspect_duration(current_state, seconds):

            limit = cls.LIMITS.get(current_state)

            if limit is not None and seconds >= limit:

                reason = (
                    f"Unusually long "
                    f"{current_state.lower().replace('_', ' ')} "
                    f"interval detected."
                )

                if reason not in reasons:
                    reasons.append(reason)

        for event in events:

            occurred_at = StudyTimer.normalize_datetime(
                event.occurred_at
            )

            if previous_at is not None:

                elapsed = (
                    occurred_at - previous_at
                ).total_seconds()

                inspect_duration(
                    state,
                    elapsed
                )

            state = StudyTimer.next_state(
                state,
                event.kind
            )

            previous_at = occurred_at

        current_seconds = 0.0

        if (
            previous_at is not None
            and state in cls.LIMITS
        ):

            current_seconds = (
                now - previous_at
            ).total_seconds()

            inspect_duration(
                state,
                current_seconds
            )

        return RecoveryStatus(
            requires_review=bool(reasons),
            timer_state=result.state,
            current_state_seconds=current_seconds,
            reasons=tuple(reasons)
        )
