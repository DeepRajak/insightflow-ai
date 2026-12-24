"""A stand-in for Google: its token endpoint, its public keys, and ID tokens signed with a key of ours.

Only the two network calls are replaced. The signature, audience, issuer and expiry are
checked by the real library.
"""
from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from urllib.parse import parse_qsl

import httpx
import jwt
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

from app.config import settings
from app.services import google_auth

CLIENT_ID = "test-client.apps.googleusercontent.com"
CLIENT_SECRET = "test-google-secret"


@lru_cache(maxsize=2)
def _key(name: str) -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@lru_cache(maxsize=1)
def _certificate() -> str:
    key, subject = _key("google"), x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "test")])
    now = datetime.now(UTC)
    return (
        x509.CertificateBuilder().subject_name(subject).issuer_name(subject).public_key(key.public_key())
        .serial_number(1).not_valid_before(now - timedelta(days=1)).not_valid_after(now + timedelta(days=1))
        .sign(key, hashes.SHA256()).public_bytes(serialization.Encoding.PEM).decode()
    )


class FakeGoogle:
    def __init__(self, monkeypatch) -> None:
        self.asked: list[dict[str, str]] = []  # what was sent to the token endpoint
        self.key_downloads = 0
        self.answer = lambda form: httpx.Response(200, json={"id_token": self.token(form["code"])})
        self.keys = lambda: httpx.Response(
            200, json={"k1": _certificate()}, headers={"cache-control": "public, max-age=3600"}
        )
        monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", CLIENT_ID)
        monkeypatch.setattr(settings, "GOOGLE_CLIENT_SECRET", CLIENT_SECRET)
        monkeypatch.setattr(google_auth, "_keys", google_auth._Keys())
        monkeypatch.setattr(google_auth, "_download", self._download)
        monkeypatch.setattr(
            google_auth, "_client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(self._exchange))
        )

    def _exchange(self, request: httpx.Request) -> httpx.Response:
        assert str(request.url) == google_auth.TOKEN_URL
        form = dict(parse_qsl(request.content.decode()))
        self.asked.append(form)
        return self.answer(form)

    def _download(self, url: str) -> httpx.Response:
        self.key_downloads += 1
        return self.keys()

    def token(self, email: str, *, signed_by: str = "google", **claims) -> str:
        """An ID token for this address. In these tests the popup's code is simply the address."""
        now = int(time.time())
        said = {
            "iss": "https://accounts.google.com", "aud": CLIENT_ID, "sub": "1", "iat": now, "exp": now + 3600,
            "email": email, "email_verified": True, "name": "Ada Lovelace", **claims,
        }
        return jwt.encode(said, _key(signed_by), algorithm="RS256", headers={"kid": "k1"})
