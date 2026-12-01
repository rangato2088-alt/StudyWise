
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional


@dataclass
class AVLNode:

    key: tuple[datetime, int]

    height: int = 1

    left: Optional["AVLNode"] = None

    right: Optional["AVLNode"] = None


class AVLTree:

    def __init__(self):

        self.root = None

        self._size = 0


    def __len__(self):

        return self._size


    # =====================================
    # VALIDATION
    # =====================================

    @staticmethod
    def normalize_deadline(deadline):

        if not isinstance(deadline, datetime):

            raise ValueError(
                "Deadline must be a datetime."
            )

        if deadline.utcoffset() is not None:

            deadline = deadline.astimezone(
                timezone.utc
            ).replace(tzinfo=None)

        return deadline


    def make_key(self, deadline, task_id):

        if type(task_id) is not int or task_id <= 0:

            raise ValueError(
                "Task ID must be a positive integer."
            )

        return (
            self.normalize_deadline(deadline),
            task_id
        )


    # =====================================
    # HEIGHT AND BALANCE
    # =====================================

    @staticmethod
    def height(node):

        return node.height if node else 0


    def update_height(self, node):

        node.height = 1 + max(
            self.height(node.left),
            self.height(node.right)
        )


    def balance_factor(self, node):

        if node is None:
            return 0

        return (
            self.height(node.left)
            - self.height(node.right)
        )


    # =====================================
    # RIGHT ROTATION
    # =====================================

    def rotate_right(self, node):

        new_root = node.left

        transferred = new_root.right

        new_root.right = node

        node.left = transferred

        self.update_height(node)

        self.update_height(new_root)

        return new_root


    # =====================================
    # LEFT ROTATION
    # =====================================

    def rotate_left(self, node):

        new_root = node.right

        transferred = new_root.left

        new_root.left = node

        node.right = transferred

        self.update_height(node)

        self.update_height(new_root)

        return new_root


    # =====================================
    # REBALANCE TREE
    # =====================================

    def rebalance(self, node):

        self.update_height(node)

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


    # =====================================
    # INSERT
    # =====================================

    def insert(self, deadline, task_id):

        key = self.make_key(
            deadline,
            task_id
        )

        self.root, inserted = self._insert(
            self.root,
            key
        )

        if inserted:

            self._size += 1

        return inserted


    def _insert(self, node, key):

        if node is None:

            return AVLNode(key), True

        if key < node.key:

            node.left, inserted = self._insert(
                node.left,
                key
            )

        elif key > node.key:

            node.right, inserted = self._insert(
                node.right,
                key
            )

        else:

            return node, False

        return self.rebalance(node), inserted


    # =====================================
    # SEARCH
    # =====================================

    def search(self, deadline, task_id):

        key = self.make_key(
            deadline,
            task_id
        )

        current = self.root

        while current is not None:

            if key == current.key:

                return True

            if key < current.key:

                current = current.left

            else:

                current = current.right

        return False


    # =====================================
    # MINIMUM DEADLINE
    # =====================================

    @staticmethod
    def minimum_node(node):

        if node is None:

            return None

        while node.left is not None:

            node = node.left

        return node


    def earliest_deadline(self):

        node = self.minimum_node(self.root)

        return node.key if node else None


    # =====================================
    # DELETE
    # =====================================

    def delete(self, deadline, task_id):

        key = self.make_key(
            deadline,
            task_id
        )

        self.root, deleted = self._delete(
            self.root,
            key
        )

        if deleted:

            self._size -= 1

        return deleted


    def _delete(self, node, key):

        if node is None:

            return None, False

        if key < node.key:

            node.left, deleted = self._delete(
                node.left,
                key
            )

        elif key > node.key:

            node.right, deleted = self._delete(
                node.right,
                key
            )

        else:

            deleted = True

            if node.left is None:

                return node.right, True

            if node.right is None:

                return node.left, True

            successor = self.minimum_node(
                node.right
            )

            node.key = successor.key

            node.right, _ = self._delete(
                node.right,
                successor.key
            )

        return self.rebalance(node), deleted


    # =====================================
    # UPDATE DEADLINE
    # =====================================

    def update_deadline(
        self,
        task_id,
        old_deadline,
        new_deadline
    ):

        old_key = self.make_key(
            old_deadline,
            task_id
        )

        new_key = self.make_key(
            new_deadline,
            task_id
        )

        if not self.search(*old_key):

            return False

        if old_key == new_key:

            return True

        if self.search(*new_key):

            raise ValueError(
                "New deadline entry already exists."
            )

        self.delete(*old_key)

        self.insert(*new_key)

        return True


    # =====================================
    # IN-ORDER TRAVERSAL
    # =====================================

    def inorder(self):

        results = []

        def visit(node):

            if node is None:

                return

            visit(node.left)

            results.append(node.key)

            visit(node.right)

        visit(self.root)

        return results


    # =====================================
    # DEADLINE RANGE SEARCH
    # =====================================

    def range_search(self, start, end):

        start = self.normalize_deadline(start)

        end = self.normalize_deadline(end)

        if end < start:

            raise ValueError(
                "End must not be before start."
            )

        results = []

        def visit(node):

            if node is None:

                return

            deadline = node.key[0]

            if deadline >= start:

                visit(node.left)

            if start <= deadline <= end:

                results.append(node.key)

            if deadline <= end:

                visit(node.right)

        visit(self.root)

        return results


    # =====================================
    # OVERDUE TASKS
    # =====================================

    def overdue_tasks(self, current_time):

        current_time = self.normalize_deadline(
            current_time
        )

        results = []

        def visit(node):

            if node is None:

                return

            visit(node.left)

            if node.key[0] < current_time:

                results.append(node.key)

                visit(node.right)

        visit(self.root)

        return results


    # =====================================
    # VERIFY AVL INVARIANTS
    # =====================================

    def is_valid(self):

        def inspect(node, lower, upper):

            if node is None:

                return True, 0, 0

            if lower is not None and node.key <= lower:

                return False, 0, 0

            if upper is not None and node.key >= upper:

                return False, 0, 0

            left_valid, left_height, left_count = inspect(
                node.left,
                lower,
                node.key
            )

            right_valid, right_height, right_count = inspect(
                node.right,
                node.key,
                upper
            )

            expected_height = 1 + max(
                left_height,
                right_height
            )

            valid = (
                left_valid
                and right_valid
                and abs(left_height - right_height) <= 1
                and node.height == expected_height
            )

            return (
                valid,
                expected_height,
                left_count + right_count + 1
            )

        valid, _, count = inspect(
            self.root,
            None,
            None
        )

        return valid and count == self._size
