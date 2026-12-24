"""Keep someone else's server from holding up this one.

A database can be slow, go quiet or never stop sending, on purpose or not. So its rows are
read in threads kept for that, one source at a time, over a line that is cut when the time is up.
"""
from __future__ import annotations

import asyncio
import contextlib
import functools
import selectors
import socket
import threading
import time
from collections.abc import AsyncIterator, Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from typing import Any, TypeVar

from app.services.connectors.errors import (
    TOO_SLOW,
    UNREACHABLE,
    SourceError,
    TooLarge,
    explained,
    other,
)

T = TypeVar("T")

LOAD_SECONDS = 180
TEST_SECONDS = 20
_LOAD_WAIT = 300
_TEST_WAIT = 15
_DIAL_SECONDS = 10
_PIECE = 1 << 16

_loading = asyncio.Semaphore(1)
_testing = asyncio.Semaphore(2)
_load_thread = ThreadPoolExecutor(1, "source-load")
_test_threads = ThreadPoolExecutor(2, "source-test")


@contextlib.asynccontextmanager
async def _turn(lane: asyncio.Semaphore, wait: float, busy: str) -> AsyncIterator[None]:
    try:
        async with asyncio.timeout(wait):
            await lane.acquire()
    except TimeoutError:
        raise SourceError(busy) from None
    try:
        yield
    finally:
        lane.release()


def loading() -> contextlib.AbstractAsyncContextManager[None]:
    """One source at a time. Hold it until the rows are cleaned: they wait for that in memory.

    Take it before `heavy_work()`, never inside.
    """
    return _turn(_loading, _LOAD_WAIT, "Another source is still being read. Try again in a few minutes.")


def testing() -> contextlib.AbstractAsyncContextManager[None]:
    return _turn(_testing, _TEST_WAIT, "Other connections are being tested right now. Try again in a minute.")


async def in_load_thread(work: Callable[[], T]) -> T:
    return await _run(_load_thread, work)


async def in_test_thread(work: Callable[[], T]) -> T:
    return await _run(_test_threads, work)


async def _run(pool: ThreadPoolExecutor, work: Callable[[], T]) -> T:
    return await asyncio.get_running_loop().run_in_executor(pool, functools.partial(explained, work, failed=other()))


class Line:
    """Carries bytes between a driver and its server until the time is up.

    No driver here can be interrupted while it waits for a server, and closing its connection from
    another thread is not safe. So a driver connects to `port` on this machine, and this hangs up
    on both. What passes is not looked at, so encryption stays between the driver and the server.
    """

    def __init__(self, hosts: list[str], port: int, seconds: float, most: int | None) -> None:
        self.reason: Exception | None = None  # why it was cut, when nobody asked for that
        self._end = time.monotonic() + seconds
        self._most = most
        self._hung_up = False
        self._far = self._dial(hosts, port)
        self._door = socket.create_server(("127.0.0.1", 0), backlog=1)
        self.port: int = self._door.getsockname()[1]
        threading.Thread(target=self._carry, name="source-line", daemon=True).start()

    def _dial(self, hosts: list[str], port: int) -> socket.socket:
        for host in hosts:
            with contextlib.suppress(OSError, OverflowError, UnicodeError):  # the next address may work
                return socket.create_connection(
                    (host, port), timeout=min(_DIAL_SECONDS, max(self._end - time.monotonic(), 0.1)),
                )
        raise SourceError(UNREACHABLE)

    def cut(self) -> None:
        self._hung_up = True
        for end in (self._far, self._door):
            with contextlib.suppress(OSError):
                end.shutdown(socket.SHUT_RDWR)

    def _stop(self, reason: Exception) -> None:
        if not self._hung_up:
            self.reason = reason

    def _carry(self) -> None:
        with self._far, self._door, contextlib.suppress(OSError):  # someone hung up; the driver will say so
            self._door.settimeout(_DIAL_SECONDS)
            near, _ = self._door.accept()
            self._door.close()
            with near:
                try:
                    self._pass_on(near, self._far)
                except TimeoutError:  # nothing to carry, or one side stopped taking it
                    self._stop(SourceError(TOO_SLOW))

    def _pass_on(self, near: socket.socket, far: socket.socket) -> None:
        other_end = {near: far, far: near}
        received = 0
        with selectors.DefaultSelector() as ready:
            for end in other_end:
                with contextlib.suppress(OSError):  # small messages go at once
                    end.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                ready.register(end, selectors.EVENT_READ)
            while ready.get_map():
                left = self._end - time.monotonic()
                if left <= 0:
                    raise TimeoutError
                for key, _ in ready.select(left):
                    source: Any = key.fileobj
                    data = source.recv(_PIECE)
                    if not data:  # it has said everything, and may still be listening
                        ready.unregister(source)
                        other_end[source].shutdown(socket.SHUT_WR)
                        continue
                    received = received + len(data) if source is far else 0
                    if self._most and received > self._most:
                        self._stop(TooLarge(
                            f"The database sent more than {self._most // 1_000_000} MB at once. "
                            "Connect a view without the long text."
                        ))
                        return
                    other_end[source].settimeout(left)
                    other_end[source].sendall(data)


@contextlib.contextmanager
def line_to(
    cfg: dict[str, Any], addresses: list[str], port: int, seconds: float, most: int | None = None
) -> Iterator[Line]:
    """A line to the database in `cfg`, at one of the `addresses` that were checked.

    `most` is how many bytes it may send in answer to one request, for a driver that keeps a whole
    answer in memory.
    """
    line = Line(addresses or [cfg["host"]], int(cfg.get("port") or port), seconds, most)
    try:
        yield line
    except Exception:
        if line.reason:
            raise line.reason from None
        raise
    finally:
        line.cut()
