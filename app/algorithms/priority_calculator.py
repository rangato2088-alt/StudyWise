
from dataclasses import dataclass
from datetime import datetime, timezone
from fractions import Fraction


@dataclass(frozen=True)
class PriorityResult:

    urgency_u: int
    importance_i: int
    workload_w: int
    dependency_b: int
    difficulty_d: int
    waiting_age_a: int
    priority_score: int
    capacity_before_deadline_minutes: int
    overdue_flag: bool


class PriorityCalculator:

    @staticmethod
    def normalize_datetime(value):

        if not isinstance(value, datetime):
            raise ValueError("Invalid datetime.")

        if value.utcoffset() is not None:

            value = value.astimezone(
                timezone.utc
            ).replace(tzinfo=None)

        return value


    @staticmethod
    def validate_integer(value, name, minimum, maximum=None):

        if type(value) is not int or value < minimum:

            raise ValueError(f"Invalid {name}.")

        if maximum is not None and value > maximum:

            raise ValueError(f"Invalid {name}.")

        return value


    # ========================================
    # URGENCY
    # ========================================

    @classmethod
    def calculate_urgency(cls, deadline, now):

        now = cls.normalize_datetime(now)

        if deadline is None:

            return 1

        deadline = cls.normalize_datetime(deadline)

        hours = (
            deadline - now
        ).total_seconds() / 3600

        if hours <= 24:
            return 5

        if hours <= 72:
            return 4

        if hours <= 168:
            return 3

        return 2


    # ========================================
    # WORKLOAD PRESSURE
    # ========================================

    @classmethod
    def calculate_workload(
        cls,
        remaining_focus_minutes,
        usable_focus_minutes
    ):

        cls.validate_integer(
            remaining_focus_minutes,
            "remaining focus minutes",
            1
        )

        cls.validate_integer(
            usable_focus_minutes,
            "usable focus minutes",
            0,
            4294967295
        )

        if usable_focus_minutes == 0:

            return 5

        ratio = Fraction(
            remaining_focus_minutes,
            usable_focus_minutes
        )

        if ratio <= Fraction(1, 4):
            return 1

        if ratio <= Fraction(1, 2):
            return 2

        if ratio <= Fraction(3, 4):
            return 3

        if ratio <= 1:
            return 4

        return 5


    # ========================================
    # DEPENDENCY IMPACT
    # ========================================

    @classmethod
    def calculate_dependency(
        cls,
        unfinished_successor_count
    ):

        cls.validate_integer(
            unfinished_successor_count,
            "unfinished successor count",
            0
        )

        return min(
            unfinished_successor_count,
            5
        )


    # ========================================
    # WAITING AGE
    # ========================================

    @classmethod
    def calculate_waiting_age(cls, created_at, now):

        created_at = cls.normalize_datetime(
            created_at
        )

        now = cls.normalize_datetime(now)

        if created_at > now:

            raise ValueError(
                "Task creation time cannot be in the future."
            )

        days = (now - created_at).days

        return min(days, 5)


    # ========================================
    # SIX-FACTOR FORMULA
    # ========================================

    @classmethod
    def calculate_score(cls, u, i, w, b, d, a):

        cls.validate_integer(u, "urgency", 1, 5)
        cls.validate_integer(i, "importance", 1, 5)
        cls.validate_integer(w, "workload", 1, 5)
        cls.validate_integer(b, "dependency", 0, 5)
        cls.validate_integer(d, "difficulty", 1, 5)
        cls.validate_integer(a, "waiting age", 0, 5)

        return (
            8 * u
            + 5 * i
            + 3 * w
            + 2 * b
            + d
            + a
        )


    # ========================================
    # COMPLETE PRIORITY EVALUATION
    # ========================================

    @classmethod
    def evaluate(
        cls,
        *,
        importance,
        difficulty,
        remaining_focus_minutes,
        usable_focus_minutes,
        unfinished_successor_count,
        created_at,
        now,
        deadline=None
    ):

        now = cls.normalize_datetime(now)

        if deadline is not None:

            deadline = cls.normalize_datetime(
                deadline
            )

        u = cls.calculate_urgency(
            deadline,
            now
        )

        i = cls.validate_integer(
            importance,
            "importance",
            1,
            5
        )

        w = cls.calculate_workload(
            remaining_focus_minutes,
            usable_focus_minutes
        )

        b = cls.calculate_dependency(
            unfinished_successor_count
        )

        d = cls.validate_integer(
            difficulty,
            "difficulty",
            1,
            5
        )

        a = cls.calculate_waiting_age(
            created_at,
            now
        )

        score = cls.calculate_score(
            u, i, w, b, d, a
        )

        overdue = (
            deadline is not None
            and deadline < now
        )

        return PriorityResult(
            urgency_u=u,
            importance_i=i,
            workload_w=w,
            dependency_b=b,
            difficulty_d=d,
            waiting_age_a=a,
            priority_score=score,
            capacity_before_deadline_minutes=usable_focus_minutes,
            overdue_flag=overdue
        )
