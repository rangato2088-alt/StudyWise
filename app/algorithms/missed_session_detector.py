
from dataclasses import dataclass

from app.algorithms.study_timer import StudyTimer


@dataclass(frozen=True)
class SessionAssessment:

    status: str

    recovery_required: bool

    reason: str


class MissedSessionDetector:

    @classmethod
    def assess(
        cls,
        start,
        end,
        now,
        task_completed=False,
        task_deleted=False,
        session_states=(),
        verification_states=()
    ):

        start = StudyTimer.normalize_datetime(start)

        end = StudyTimer.normalize_datetime(end)

        now = StudyTimer.normalize_datetime(now)

        if end <= start:

            raise ValueError(
                "Invalid scheduled session duration."
            )

        session_states = set(session_states)

        verification_states = set(
            verification_states
        )

        if session_states.intersection(
            {"STARTED", "PAUSED"}
        ):

            return SessionAssessment(
                "IN_PROGRESS",
                False,
                "A study timer is still active."
            )

        if "REVIEW_REQUIRED" in session_states:

            return SessionAssessment(
                "REVIEW_REQUIRED",
                False,
                "Student progress confirmation is required."
            )

        if verification_states.intersection(
            {"UNCERTAIN", "CONFLICTED"}
        ):

            return SessionAssessment(
                "UNCERTAIN",
                False,
                "Recorded study activity requires review."
            )

        if "VERIFIED" in verification_states:

            return SessionAssessment(
                "RECORDED",
                False,
                "Study activity has been recorded."
            )

        if task_completed or task_deleted:

            return SessionAssessment(
                "NO_LONGER_REQUIRED",
                end > now,
                "The academic task no longer requires this session."
            )

        if "FINALIZED" in session_states:

            return SessionAssessment(
                "REVIEW_REQUIRED",
                False,
                "Finalized session has no verified work log."
            )

        if now < start:

            return SessionAssessment(
                "UPCOMING",
                False,
                "Scheduled study time has not started."
            )

        if now < end:

            return SessionAssessment(
                "IN_WINDOW",
                False,
                "Current time is within the scheduled session."
            )

        return SessionAssessment(
            "MISSED",
            True,
            "Scheduled study time passed without recorded activity."
        )
