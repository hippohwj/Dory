"""Trying again: an LLM call that failed (retrying), and how long to wait
after a conflict (growing_wait)."""

from __future__ import annotations

import asyncio
import inspect
import logging
import random
import time
from collections.abc import Mapping
from dataclasses import dataclass, fields
from typing import Any, Awaitable, Callable, Optional, Union

from ._errors import DoryError

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RetryPolicy:
    """Up to max_attempts tries, waiting interval_seconds after the first and
    backoff_rate times longer after each further one."""

    max_attempts: int = 3
    interval_seconds: float = 1.0
    backoff_rate: float = 2.0
    # Which exceptions to retry; all without it. May be async for an async LLM.
    should_retry: Optional[Callable[[BaseException], Union[bool, Awaitable[bool]]]] = None

    @staticmethod
    def of(settings: Optional[Mapping[str, Any]]) -> Optional[RetryPolicy]:
        """The policy of an adapter's compute_retry setting."""
        if settings is None:
            return None
        unknown = set(settings) - {f.name for f in fields(RetryPolicy)}
        if unknown:
            raise ValueError(f"unknown dory compute_retry settings: {', '.join(sorted(unknown))}")
        return RetryPolicy(**settings)


def retrying(call: Callable[..., Any], policy: Optional[RetryPolicy]) -> Callable[..., Any]:
    """A Reason call's callback, tried again as the policy says: to the core that is one Reason
    call. A DoryError is not retried."""
    if policy is None or policy.max_attempts <= 1:
        return call
    delays = [policy.interval_seconds * policy.backoff_rate**n for n in range(policy.max_attempts - 1)]

    if inspect.iscoroutinefunction(call):

        async def again_async(*args: Any) -> Any:
            for n, delay in enumerate(delays, 1):
                try:
                    return await call(*args)
                except DoryError:
                    raise
                except Exception as exc:
                    wanted = policy.should_retry is None or policy.should_retry(exc)
                    if inspect.isawaitable(wanted):
                        wanted = await wanted
                    if not wanted:
                        raise
                    _failed(n, exc)
                await asyncio.sleep(delay)
            return await call(*args)

        return again_async

    if inspect.iscoroutinefunction(policy.should_retry):
        raise TypeError("a sync LLM call with an async should_retry")

    def again(*args: Any) -> Any:
        for n, delay in enumerate(delays, 1):
            try:
                return call(*args)
            except DoryError:
                raise
            except Exception as exc:
                if policy.should_retry is not None and not policy.should_retry(exc):
                    raise
                _failed(n, exc)
            time.sleep(delay)
        return call(*args)

    return again


def _failed(tries: int, exc: Exception) -> None:
    logger.debug(f"Dory LLM call: try {tries} failed: {type(exc).__name__}: {exc}")


def growing_wait(base: float, longest: float, failures: int) -> float:
    """The wait after the failures-th failure (1 for the first), in seconds:
    base after the first, twice as long after each further one, up to
    longest; a random time in the second half of that, so that workflows
    that failed together do not come back together."""
    return min(longest, base * 2 ** min(failures - 1, 30)) * random.uniform(0.5, 1.0)
