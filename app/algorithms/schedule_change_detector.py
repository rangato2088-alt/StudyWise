
from dataclasses import dataclass


@dataclass(frozen=True)
class ScheduleChange:

    change_kind: str

    old_block: object = None

    new_block: object = None

    reason: str = ""


class ScheduleChangeDetector:

    @staticmethod
    def exact_key(block):

        return (
            block.kind,
            block.task_id,
            block.start,
            block.end
        )

    @staticmethod
    def move_key(block):

        return (
            block.kind,
            block.task_id,
            block.end - block.start
        )

    @classmethod
    def compare(
        cls,
        old_blocks,
        new_blocks,
        locked_blocks=()
    ):

        old = sorted(
            old_blocks,
            key=lambda block: block.start
        )

        new = sorted(
            new_blocks,
            key=lambda block: block.start
        )

        locked = list(locked_blocks)

        changes = []

        used_new = set()

        unmatched_old = []

        # Validate protected locked sessions.

        for block in locked:

            if block not in old:

                raise ValueError(
                    "Locked block is missing "
                    "from the original schedule."
                )

            if block not in new:

                raise ValueError(
                    "A locked session cannot "
                    "be moved or removed."
                )

        # Match unchanged blocks first.

        for old_block in old:

            match = next(
                (
                    index
                    for index, new_block
                    in enumerate(new)

                    if index not in used_new

                    and cls.exact_key(old_block)
                    == cls.exact_key(new_block)
                ),
                None
            )

            if match is None:

                unmatched_old.append(
                    old_block
                )

                continue

            used_new.add(match)

            changes.append(
                ScheduleChange(
                    "KEEP",
                    old_block,
                    new[match],
                    "Existing session preserved."
                )
            )

        # Match moved study sessions.

        for old_block in unmatched_old:

            match = None

            if old_block.kind == "STUDY":

                candidates = [
                    index

                    for index, new_block
                    in enumerate(new)

                    if index not in used_new

                    and cls.move_key(old_block)
                    == cls.move_key(new_block)
                ]

                if candidates:

                    match = min(
                        candidates,

                        key=lambda index: abs(
                            (
                                new[index].start
                                - old_block.start
                            ).total_seconds()
                        )
                    )

            if match is not None:

                used_new.add(match)

                changes.append(
                    ScheduleChange(
                        "MOVE",
                        old_block,
                        new[match],
                        "Study session rescheduled."
                    )
                )

            else:

                changes.append(
                    ScheduleChange(
                        "REMOVE",
                        old_block,
                        None,
                        "Original block is not "
                        "retained in the new plan."
                    )
                )

        # Identify newly introduced sessions.

        for index, new_block in enumerate(new):

            if index not in used_new:

                changes.append(
                    ScheduleChange(
                        "ADD",
                        None,
                        new_block,
                        "New calendar block allocated."
                    )
                )

        return changes

    @staticmethod
    def summarize(changes):

        counts = {
            "KEEP": 0,
            "MOVE": 0,
            "REMOVE": 0,
            "ADD": 0
        }

        for change in changes:

            if change.change_kind not in counts:

                raise ValueError(
                    "Invalid schedule change type."
                )

            counts[change.change_kind] += 1

        return counts
