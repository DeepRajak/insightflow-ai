"""Sign in with Google: turn what the browser got from Google into a proven address and a name.

The site sends either a `code` from Google's popup, which is exchanged here for an ID token,
or an ID token directly (`credential`). Both end in the same check of Google's signature.
"""
from __future__ import annotations

import asyncio
import logging
import re
import time
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any

import httpx

from app.config import settings

logger = logging.getLogger(__name__)

TOKEN_URL = "https://oauth2.googleapis.com/token"
_TIMEOUT = 10
_REFUSED = "Google did not accept that sign-in. It may have expired. Try again."
_UNREACHABLE = "Google is not answering right now. Try again in a minute, or sign in with a password."
_NOT_SET_UP = "Google sign-in is not set up on this server. Sign in with a password instead."


class GoogleRefused(Exception):
    """Google, or our check of its answer, said no. The message is safe to show."""


class GoogleUnavailable(Exception):
    """Not set up here, or Google cannot be reached. The message is safe to show."""


@dataclass(frozen=True)
class GooglePerson:
    email: str
    name: str


def client_id() -> str | None:
    """For the button on the site. None when a code from it could not be exchanged."""
    ready = (settings.GOOGLE_CLIENT_ID or "").strip() and (settings.GOOGLE_CLIENT_SECRET or "").strip()
    return settings.GOOGLE_CLIENT_ID.strip() if ready else None


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=_TIMEOUT)


async def _exchange(code: str) -> str:
    """Trade the popup's one-time code for an ID token."""
    if not client_id():
        raise GoogleUnavailable(_NOT_SET_UP)
    try:
        async with _client() as client:
            res = await client.post(TOKEN_URL, data={
                "code": code, "grant_type": "authorization_code", "redirect_uri": "postmessage",
                "client_id": client_id(), "client_secret": settings.GOOGLE_CLIENT_SECRET.strip(),
            })
        answer = res.json()
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Google token exchange failed: %s", type(exc).__name__)
        raise GoogleUnavailable(_UNREACHABLE) from exc
    answer = answer if isinstance(answer, dict) else {}
    if res.status_code == 200 and isinstance(answer.get("id_token"), str):
        return answer["id_token"]
    reason = str(answer.get("error"))[:60]  # Google's short name for it, never a token
    logger.warning("Google token exchange answered %s: %s", res.status_code, reason)
    if reason in ("invalid_client", "unauthorized_client", "redirect_uri_mismatch"):
        raise GoogleUnavailable(_NOT_SET_UP)  # our settings are wrong: trying again cannot help
    if res.status_code == 429 or res.status_code >= 500:
        raise GoogleUnavailable(_UNREACHABLE)
    raise GoogleRefused(_REFUSED)


def _download(url: str) -> httpx.Response:
    return httpx.get(url, timeout=_TIMEOUT)


class _Keys:
    """Stands in for google-auth's own downloader, which fetches Google's public keys at every sign-in.

    Google says how long they stay good, usually some hours, and they are kept that long.
    """

    def __init__(self) -> None:
        self._kept: SimpleNamespace | None = None
        self._until = 0.0

    def __call__(self, url: str, method: str = "GET", **_: Any) -> SimpleNamespace:
        if self._kept and time.monotonic() < self._until:
            return self._kept
        res = _download(url)
        answer = SimpleNamespace(status=res.status_code, headers=res.headers, data=res.content)
        if res.status_code == 200:
            told = re.search(r"max-age=(\d+)", res.headers.get("cache-control", ""))
            age = res.headers.get("age", "0")
            left = int(told.group(1)) - (int(age) if age.isdecimal() else 0) if told else 0
            self._kept, self._until = answer, time.monotonic() + left
        return answer


_keys = _Keys()


def _verify(token: str) -> dict[str, Any]:
    """Runs in a thread: it may load the library, fetch keys, and then checks a signature."""
    from google.auth import exceptions  # not at the top, so start-up does not wait for them
    from google.oauth2 import id_token

    try:
        return id_token.verify_oauth2_token(
            token, _keys, settings.GOOGLE_CLIENT_ID.strip(), clock_skew_in_seconds=10
        )
    except (httpx.HTTPError, exceptions.TransportError) as exc:
        logger.warning("Google's public keys could not be fetched: %s", type(exc).__name__)
        raise GoogleUnavailable(_UNREACHABLE) from exc
    except (ValueError, KeyError, exceptions.GoogleAuthError) as exc:
        # The library's text can quote the token, so only the kind of error is logged.
        logger.warning("A Google ID token was refused: %s", type(exc).__name__)
        raise GoogleRefused(_REFUSED) from exc


async def who_is(*, code: str | None = None, credential: str | None = None) -> GooglePerson:
    if not (settings.GOOGLE_CLIENT_ID or "").strip():
        raise GoogleUnavailable(_NOT_SET_UP)
    token = await _exchange(code) if code else credential or ""
    said = await asyncio.to_thread(_verify, token)
    email = str(said.get("email") or "").strip().lower()
    if not email or said.get("email_verified") is not True:
        raise GoogleRefused("Google has not confirmed the email address of that account yet.")
    name = "".join(c for c in str(said.get("name") or "") if c.isprintable()).strip()
    return GooglePerson(email=email, name=name[:120] or email.split("@")[0][:120])
