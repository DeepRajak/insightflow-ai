"""Password hashing: bcrypt, cost 12, off the event loop.

One hash takes about a third of a second here and several on the free server, which is
long enough to stall every other visitor. Two threads of their own do the work, so a
burst of sign-ins cannot use up the threads that files and queries need either.
"""
from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor

import bcrypt

MIN_LENGTH = 8
MAX_BYTES = 72  # bcrypt reads no further

_POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="password")
# A random password nobody has. It is checked when there is no account, so both answers take as long.
_NOBODY = "$2b$12$2E.9WPldu3GuzdjsqHO9Q.JZz7os6tJI5T58G9kAgBDTwpTOaI.KC"


def password_problem(plain: str) -> str | None:
    """Why this cannot be a password, or None when it can."""
    if len(plain) < MIN_LENGTH:
        return f"Use a password of at least {MIN_LENGTH} characters."
    try:
        size = len(plain.encode())
    except UnicodeEncodeError:
        size = 0
    if not size or "\0" in plain:
        return "That password contains a character that cannot be used. Type it again."
    if size > MAX_BYTES:
        return f"That password is too long. Use at most {MAX_BYTES} characters, fewer with accents or emoji."
    return None


def _check(plain: str, hashed: str | None) -> bool:
    # Cut at 72 bytes like the old version did, so a longer password set back then still works.
    data = plain.encode("utf-8", "surrogatepass")[:MAX_BYTES]
    possible = hashed is not None and b"\0" not in data
    matches = bcrypt.checkpw(data.replace(b"\0", b"?"), (hashed if possible else _NOBODY).encode())
    return possible and matches


async def hash_password(plain: str) -> str:
    def _hash() -> str:
        return bcrypt.hashpw(plain.encode(), bcrypt.gensalt(12)).decode()

    return await asyncio.get_running_loop().run_in_executor(_POOL, _hash)


async def verify_password(plain: str, hashed: str | None) -> bool:
    """False for a wrong password, and for an account that has none. Both take the same time."""
    return await asyncio.get_running_loop().run_in_executor(_POOL, _check, plain, hashed)
