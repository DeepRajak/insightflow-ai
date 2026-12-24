"""One heavy job at a time.

Reading and cleaning a file takes six to seven times its size in memory, and the free server
has 512 MB for everything. Two at once can end the process, and every running job with it.
Anything that loads a whole dataset goes through here.

Never wait for someone else's server inside a turn, because everyone waits with you. See
`services/connectors/guard.py`.
"""
from __future__ import annotations

import asyncio

_one_at_a_time = asyncio.Semaphore(1)


def heavy_work() -> asyncio.Semaphore:
    """Use as `async with heavy_work():`. Do not nest it: the inner one would wait forever."""
    return _one_at_a_time
