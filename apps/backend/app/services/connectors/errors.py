"""What went wrong with a file or a source, in words that can be shown to anyone in the workspace."""
from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any, TypeVar

from app.utils.net import BlockedHost

logger = logging.getLogger(__name__)
T = TypeVar("T")


class SourceError(ValueError):
    """The message is a plain sentence. It never holds a password, a token or a full address."""


class TooLarge(ValueError):
    """The data is more than this server can hold. The message says the limit and what to do."""


SAFE_TO_SHOW = (TooLarge, SourceError, BlockedHost)  # their messages are plain sentences without secrets

UNREACHABLE = "The database could not be reached. Check the host and the port, and that it accepts outside connections."
REFUSED = "The database refused the user name or the password."
NO_DATABASE = "There is no database with that name on this server."
NOT_ALLOWED = "This user is not allowed to read the table."
TOO_SLOW = "The database took too long to answer. Connect a smaller table, or a view with the last two years."


def no_table(table: str) -> str:
    return f"There is no table called {table!r}. It may have been renamed or removed."


def other(code: object = None) -> str:
    return f"The database answered with an error{f' (code {code})' if code else ''}. Test the connection again."


def is_panic(exc: BaseException) -> bool:
    """A fault inside a Rust library. It is not an Exception, and each library has its own class for it."""
    return type(exc).__name__ == "PanicException"


def explained(work: Callable[..., T], *args: Any, failed: str) -> T:
    """Run a reader. Whatever goes wrong becomes a sentence for people."""
    try:
        return work(*args)
    except SAFE_TO_SHOW:
        raise
    except BaseException as exc:
        if not isinstance(exc, Exception) and not is_panic(exc):
            raise
        logger.warning("Reading failed: %s", type(exc).__name__, exc_info=True)
        raise SourceError(failed) from exc
