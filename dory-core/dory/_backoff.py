"""How long to wait before trying again something that failed because of
other transactions."""

from __future__ import annotations

import random


def growing_wait(base: float, longest: float, failures: int) -> float:
    """The wait after the failures-th failure (1 for the first), in seconds:
    base after the first, twice as long after each further one, up to
    longest; a random time in the second half of that, so that workflows
    that failed together do not come back together."""
    return min(longest, base * 2 ** min(failures - 1, 30)) * random.uniform(0.5, 1.0)
