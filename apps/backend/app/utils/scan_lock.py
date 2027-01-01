"""One scan of a dataset at a time.

A scan looks up whether it has reported a finding before, and saves the new ones at its end. Two at
once both find nothing and save the same finding twice. There is one process, so a lock in memory is
enough.
"""
from __future__ import annotations

import asyncio
import uuid
import weakref

# A lock is forgotten once nobody holds it or waits for it.
_locks: weakref.WeakValueDictionary[str, asyncio.Lock] = weakref.WeakValueDictionary()


def one_scan(dataset_id: uuid.UUID | str) -> asyncio.Lock:
    """Use as `async with one_scan(ds.id):` around `scan_dataset`, which commits at its end.

    Take it before the first query of the session, or right after a commit: waiting with an open
    transaction keeps a database connection from everyone else.
    """
    return _locks.setdefault(str(dataset_id), asyncio.Lock())
