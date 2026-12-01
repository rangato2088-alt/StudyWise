
from dataclasses import dataclass
from datetime import datetime, timezone


@dataclass(frozen=True)
class CalendarInterval:

    interval_id: int
    start: datetime
    end: datetime
    locked: bool = False


@dataclass
class IntervalNode:

    interval: CalendarInterval
    max_end: datetime
    height: int = 1
    left: "IntervalNode | None" = None
    right: "IntervalNode | None" = None


class IntervalAVLTree:

    def __init__(self):

        self.root = None
        self._intervals = {}

    def __len__(self):

        return len(self._intervals)

    @staticmethod
    def normalize(value):

        if not isinstance(value, datetime):
            raise ValueError("Invalid datetime.")

        if value.utcoffset() is not None:

            return value.astimezone(
                timezone.utc
            ).replace(tzinfo=None)

        return value

    @staticmethod
    def validate_id(interval_id):

        if type(interval_id) is not int or interval_id <= 0:

            raise ValueError("Invalid interval ID.")

    @classmethod
    def validate_range(cls, start, end):

        start = cls.normalize(start)
        end = cls.normalize(end)

        if end <= start:

            raise ValueError("End must be after start.")

        return start, end

    @staticmethod
    def key(interval):

        return interval.start, interval.interval_id

    @staticmethod
    def height(node):

        return node.height if node else 0

    # UPDATE AUGMENTED NODE VALUES

    def refresh(self, node):

        node.height = 1 + max(
            self.height(node.left),
            self.height(node.right)
        )

        endings = [node.interval.end]

        if node.left:
            endings.append(node.left.max_end)

        if node.right:
            endings.append(node.right.max_end)

        node.max_end = max(endings)

    def balance_factor(self, node):

        return (
            self.height(node.left)
            - self.height(node.right)
        )

    # AVL ROTATIONS

    def rotate_left(self, node):

        new_root = node.right

        node.right = new_root.left
        new_root.left = node

        self.refresh(node)
        self.refresh(new_root)

        return new_root

    def rotate_right(self, node):

        new_root = node.left

        node.left = new_root.right
        new_root.right = node

        self.refresh(node)
        self.refresh(new_root)

        return new_root

    def rebalance(self, node):

        self.refresh(node)

        balance = self.balance_factor(node)

        if balance > 1:

            if self.balance_factor(node.left) < 0:

                node.left = self.rotate_left(
                    node.left
                )

            return self.rotate_right(node)

        if balance < -1:

            if self.balance_factor(node.right) > 0:

                node.right = self.rotate_right(
                    node.right
                )

            return self.rotate_left(node)

        return node

    # INSERT INTERVAL

    def _insert(self, node, interval):

        if node is None:

            return IntervalNode(
                interval,
                interval.end
            )

        if self.key(interval) < self.key(node.interval):

            node.left = self._insert(
                node.left,
                interval
            )

        else:

            node.right = self._insert(
                node.right,
                interval
            )

        return self.rebalance(node)

    def insert(
        self,
        interval_id,
        start,
        end,
        locked=False,
        reject_overlap=True
    ):

        self.validate_id(interval_id)

        start, end = self.validate_range(
            start, end
        )

        if type(locked) is not bool:

            raise ValueError("Invalid lock status.")

        if type(reject_overlap) is not bool:

            raise ValueError("Invalid overlap policy.")

        if interval_id in self._intervals:

            raise ValueError("Duplicate interval ID.")

        if reject_overlap and self.has_overlap(
            start, end
        ):

            raise ValueError("Calendar interval overlaps.")

        interval = CalendarInterval(
            interval_id,
            start,
            end,
            locked
        )

        self.root = self._insert(
            self.root,
            interval
        )

        self._intervals[interval_id] = interval

        return interval

    # FIND INTERVAL BY ID

    def get(self, interval_id):

        self.validate_id(interval_id)

        return self._intervals.get(interval_id)

    # FIND A SINGLE OVERLAP

    def has_overlap(self, start, end):

        start, end = self.validate_range(
            start, end
        )

        node = self.root

        while node is not None:

            interval = node.interval

            if interval.start < end and start < interval.end:

                return True

            if node.left and node.left.max_end > start:

                node = node.left

            else:

                node = node.right

        return False

    # FIND ALL OVERLAPPING INTERVALS

    def find_overlaps(self, start, end):

        start, end = self.validate_range(
            start, end
        )

        results = []

        def search(node):

            if node is None or node.max_end <= start:

                return

            search(node.left)

            interval = node.interval

            if interval.start < end and start < interval.end:

                results.append(interval)

            if interval.start < end:

                search(node.right)

        search(self.root)

        return results

    # DELETE INTERVAL

    def _delete(self, node, key):

        if node is None:
            return None

        current_key = self.key(node.interval)

        if key < current_key:

            node.left = self._delete(
                node.left, key
            )

        elif key > current_key:

            node.right = self._delete(
                node.right, key
            )

        else:

            if node.left is None:
                return node.right

            if node.right is None:
                return node.left

            successor = node.right

            while successor.left:

                successor = successor.left

            node.interval = successor.interval

            node.right = self._delete(
                node.right,
                self.key(successor.interval)
            )

        return self.rebalance(node)

    def remove(self, interval_id):

        interval = self.get(interval_id)

        if interval is None:

            return False

        if interval.locked:

            raise ValueError(
                "Locked interval cannot be removed."
            )

        self.root = self._delete(
            self.root,
            self.key(interval)
        )

        del self._intervals[interval_id]

        return True

    # GET CHRONOLOGICAL INTERVALS

    def inorder(self):

        results = []

        def visit(node):

            if node is None:
                return

            visit(node.left)

            results.append(node.interval)

            visit(node.right)

        visit(self.root)

        return results

    # IDENTIFY AVAILABLE GAPS

    def free_intervals(self, start, end):

        start, end = self.validate_range(
            start, end
        )

        cursor = start
        gaps = []

        for interval in self.find_overlaps(
            start, end
        ):

            busy_start = max(start, interval.start)

            busy_end = min(end, interval.end)

            if busy_start > cursor:

                gaps.append(
                    (cursor, busy_start)
                )

            cursor = max(cursor, busy_end)

        if cursor < end:

            gaps.append((cursor, end))

        return gaps

    # VERIFY AVL AND INTERVAL INVARIANTS

    def is_valid(self):

        seen = {}

        def verify(node, lower=None, upper=None):

            if node is None:
                return 0, None

            key = self.key(node.interval)

            if lower is not None and key <= lower:

                raise ValueError("Invalid tree order.")

            if upper is not None and key >= upper:

                raise ValueError("Invalid tree order.")

            lh, le = verify(
                node.left, lower, key
            )

            rh, re = verify(
                node.right, key, upper
            )

            expected_height = 1 + max(lh, rh)

            if node.height != expected_height:

                raise ValueError("Invalid height.")

            if abs(lh - rh) > 1:

                raise ValueError("Unbalanced AVL tree.")

            expected_end = max(

                value

                for value in (
                    node.interval.end,
                    le,
                    re
                )

                if value is not None
            )

            if node.max_end != expected_end:

                raise ValueError("Invalid max_end.")

            interval_id = node.interval.interval_id

            if interval_id in seen:

                raise ValueError("Duplicate interval.")

            seen[interval_id] = node.interval

            return expected_height, expected_end

        try:

            verify(self.root)

            return seen == self._intervals

        except ValueError:

            return False
