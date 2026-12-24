"""A queue for long jobs that run inside the web process: one at a time, first come first served.

The free server has a tenth of a processor and one AI quota for everybody, so three jobs at
once only make all three slow. A lane also knows which jobs are alive, which a row in the
database that says "running" does not.
"""
from __future__ import annotations

import asyncio
import contextlib
import uuid
from collections.abc import AsyncIterator


class Lane:
    def __init__(self, *, seconds: float) -> None:
        """`seconds` is the longest one job may take. Without it one stuck job would block the rest."""
        self._one = asyncio.Semaphore(1)
        self._seconds = seconds
        self.jobs: set[uuid.UUID] = set()  # waiting or running here, right now

    @contextlib.asynccontextmanager
    async def turn(self, job: uuid.UUID) -> AsyncIterator[None]:
        """Wait for the others, then work. Raises TimeoutError when the job takes too long."""
        self.jobs.add(job)
        try:
            async with self._one, asyncio.timeout(self._seconds):
                yield
        finally:
            self.jobs.discard(job)
