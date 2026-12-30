"""Turns for the row locks that this process's transactions begin with.

Two transactions of the process that want the same rows cannot both go on, and
on PostgreSQL the one that waits harms the one that has them: it has read the
row already when it begins to wait, which is one of the two dependencies that
make SSI give up the other. So they wait here, before they begin."""

from __future__ import annotations

import threading
from collections import Counter
from collections.abc import Collection
from typing import Optional


class Turns:
    def __init__(self) -> None:
        self._changed = threading.Condition()
        self._held: set[str] = set()
        self._wanted: Counter[str] = Counter()  # by those that go first

    def take(self, keys: Collection[str], *, first: bool, timeout: Optional[float] = None) -> bool:
        """Wait until nobody holds any of the keys, then hold them all, so
        that two that want several never wait for each other. Those that go
        first (a V) go before the others. False when the timeout passed."""
        if not keys:
            return True

        def free() -> bool:
            return not any(key in self._held or (not first and self._wanted[key]) for key in keys)

        with self._changed:
            if first:
                self._wanted.update(keys)
            try:
                if not self._changed.wait_for(free, timeout):
                    return False
                self._held.update(keys)
                return True
            finally:
                if first:
                    self._wanted.subtract(keys)
                    self._changed.notify_all()  # when it gave up

    def give_back(self, keys: Collection[str]) -> None:
        if keys:
            with self._changed:
                self._held.difference_update(keys)
                self._changed.notify_all()
