"""Tests for bounded admission control and capacity accounting in async_executor."""

from __future__ import annotations

import asyncio
import threading

import pytest

from app.core.async_executor import (
    ExecutorOverloadedError,
    run_blocking,
    set_max_in_flight,
)


def test_executor_admission_saturation_and_timeout_capacity():
    """Timed-out work holds capacity until worker completes; overload raises."""

    async def _run():
        set_max_in_flight(2)
        release_event = threading.Event()

        def slow_task():
            release_event.wait(timeout=2.0)
            return "done"

        try:
            # First task times out at 0.05s while worker is still blocked
            with pytest.raises(asyncio.TimeoutError):
                await run_blocking(slow_task, timeout=0.05)

            # Second task occupies the remaining slot
            t2 = asyncio.create_task(run_blocking(slow_task, timeout=1.0))
            await asyncio.sleep(0.02)

            # Third task must be rejected immediately with ExecutorOverloadedError
            with pytest.raises(ExecutorOverloadedError):
                await run_blocking(lambda: "fast", timeout=0.5)

            # Unblock workers and wait for capacity to be released
            release_event.set()
            assert await t2 == "done"
            await asyncio.sleep(0.05)

            # Capacity is now free again
            assert await run_blocking(lambda: "ok", timeout=0.5) == "ok"
        finally:
            release_event.set()
            set_max_in_flight(16)

    asyncio.run(_run())
