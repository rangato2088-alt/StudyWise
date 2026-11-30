
from dataclasses import dataclass


@dataclass(frozen=True)
class StudyPattern:

    focus_minutes: int
    break_minutes: int
    provisional: bool = False


@dataclass(frozen=True)
class StudyBlock:

    kind: str
    minutes: int


@dataclass(frozen=True)
class FocusCapacity:

    available_minutes: int
    focus_minutes: int
    break_minutes: int
    unused_minutes: int
    study_session_count: int


STUDY_PATTERNS = {

    "25_5": StudyPattern(25, 5),

    "35_10": StudyPattern(35, 10),

    "50_10": StudyPattern(50, 10)

}


class FocusCapacityCalculator:

    @staticmethod
    def validate_minutes(value, name):

        if type(value) is not int or value < 0:

            raise ValueError(
                f"{name} must be a non-negative integer."
            )

        return value

    # ========================================
    # STUDY STYLE
    # ========================================

    @staticmethod
    def get_pattern(
        study_style,
        temporary_trial=False
    ):

        if type(temporary_trial) is not bool:

            raise ValueError(
                "Invalid trial preference."
            )

        if study_style in STUDY_PATTERNS:

            if temporary_trial:

                raise ValueError(
                    "Trial requires an uncertain study style."
                )

            return STUDY_PATTERNS[study_style]

        if study_style == "UNSURE":

            if temporary_trial:

                return StudyPattern(
                    25,
                    5,
                    provisional=True
                )

            return None

        raise ValueError("Invalid study style.")

    @staticmethod
    def validate_pattern(pattern):

        if not isinstance(pattern, StudyPattern):

            raise ValueError(
                "A study pattern is required."
            )

        if (
            type(pattern.focus_minutes) is not int
            or pattern.focus_minutes <= 0
        ):

            raise ValueError(
                "Study duration must be positive."
            )

        if (
            type(pattern.break_minutes) is not int
            or pattern.break_minutes < 0
        ):

            raise ValueError(
                "Break duration cannot be negative."
            )

    # ========================================
    # REQUIRED CONTINUOUS TASK DURATION
    # ========================================

    @classmethod
    def required_continuous_minutes(
        cls,
        focus_minutes,
        pattern
    ):

        cls.validate_minutes(
            focus_minutes,
            "Focus minutes"
        )

        cls.validate_pattern(pattern)

        if focus_minutes == 0:

            return 0

        sessions = (

            focus_minutes
            + pattern.focus_minutes - 1

        ) // pattern.focus_minutes

        breaks = (

            sessions - 1

        ) * pattern.break_minutes

        return focus_minutes + breaks

    # ========================================
    # MAXIMUM USABLE FOCUS
    # ========================================

    @classmethod
    def calculate(
        cls,
        available_minutes,
        pattern,
        focus_limit=None
    ):

        cls.validate_minutes(
            available_minutes,
            "Available minutes"
        )

        cls.validate_pattern(pattern)

        if focus_limit is not None:

            cls.validate_minutes(
                focus_limit,
                "Focus limit"
            )

        cycle = (
            pattern.focus_minutes
            + pattern.break_minutes
        )

        full_cycles, remainder = divmod(
            available_minutes,
            cycle
        )

        maximum_focus = (

            full_cycles * pattern.focus_minutes

            + min(
                remainder,
                pattern.focus_minutes
            )

        )

        focus = maximum_focus

        if focus_limit is not None:

            focus = min(
                focus,
                focus_limit
            )

        if focus == 0:

            return FocusCapacity(
                available_minutes,
                0,
                0,
                available_minutes,
                0
            )

        sessions = (

            focus + pattern.focus_minutes - 1

        ) // pattern.focus_minutes

        breaks = (

            sessions - 1

        ) * pattern.break_minutes

        unused = (

            available_minutes
            - focus
            - breaks

        )

        return FocusCapacity(

            available_minutes=available_minutes,

            focus_minutes=focus,

            break_minutes=breaks,

            unused_minutes=unused,

            study_session_count=sessions

        )

    # ========================================
    # GENERATE STUDY AND BREAK BLOCKS
    # ========================================

    @classmethod
    def build_blocks(
        cls,
        available_minutes,
        pattern,
        focus_limit=None
    ):

        capacity = cls.calculate(

            available_minutes,

            pattern,

            focus_limit

        )

        blocks = []

        remaining = capacity.focus_minutes

        while remaining > 0:

            duration = min(

                remaining,

                pattern.focus_minutes

            )

            blocks.append(

                StudyBlock(
                    "STUDY",
                    duration
                )

            )

            remaining -= duration

            if (
                remaining > 0
                and pattern.break_minutes > 0
            ):

                blocks.append(

                    StudyBlock(
                        "BREAK",
                        pattern.break_minutes
                    )

                )

        return blocks

    # ========================================
    # CALCULATE MULTIPLE FREE INTERVALS
    # ========================================

    @classmethod
    def calculate_intervals(
        cls,
        interval_minutes,
        pattern,
        focus_limit=None
    ):

        cls.validate_pattern(pattern)

        if focus_limit is not None:

            cls.validate_minutes(
                focus_limit,
                "Focus limit"
            )

        remaining_limit = focus_limit

        total_available = 0
        total_focus = 0
        total_breaks = 0
        total_unused = 0
        total_sessions = 0

        for minutes in interval_minutes:

            result = cls.calculate(

                minutes,

                pattern,

                remaining_limit

            )

            total_available += result.available_minutes
            total_focus += result.focus_minutes
            total_breaks += result.break_minutes
            total_unused += result.unused_minutes
            total_sessions += result.study_session_count

            if remaining_limit is not None:

                remaining_limit -= result.focus_minutes

        return FocusCapacity(

            available_minutes=total_available,

            focus_minutes=total_focus,

            break_minutes=total_breaks,

            unused_minutes=total_unused,

            study_session_count=total_sessions

        )

    # ========================================
    # CHECK UNSPLITTABLE TASK PLACEMENT
    # ========================================

    @classmethod
    def can_fit_unsplittable(
        cls,
        remaining_focus_minutes,
        continuous_available_minutes,
        pattern
    ):

        cls.validate_minutes(

            continuous_available_minutes,

            "Continuous available minutes"

        )

        required = cls.required_continuous_minutes(

            remaining_focus_minutes,

            pattern

        )

        return required <= continuous_available_minutes

    # ========================================
    # BUILD A COMPLETE CONTINUOUS TASK
    # ========================================

    @classmethod
    def build_continuous_task(
        cls,
        remaining_focus_minutes,
        available_minutes,
        pattern
    ):

        if not cls.can_fit_unsplittable(

            remaining_focus_minutes,

            available_minutes,

            pattern

        ):

            return None

        return cls.build_blocks(

            available_minutes,

            pattern,

            focus_limit=remaining_focus_minutes

        )

    # ========================================
    # CHECK WHETHER FRAGMENTATION IS NECESSARY
    # ========================================

    @classmethod
    def requires_fragmentation(
        cls,
        remaining_focus_minutes,
        interval_minutes,
        pattern
    ):

        required = cls.required_continuous_minutes(

            remaining_focus_minutes,

            pattern

        )

        intervals = list(interval_minutes)

        for minutes in intervals:

            cls.validate_minutes(
                minutes,
                "Available interval"
            )

        if required == 0:

            return False

        return not any(

            minutes >= required

            for minutes in intervals

        )
