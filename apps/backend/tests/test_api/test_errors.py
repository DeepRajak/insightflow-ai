"""What Postgres refuses and SQLite, which the tests use, takes."""
from __future__ import annotations

import pytest
from sqlalchemy.exc import DBAPIError

from app.api import metrics
from app.main import app


@pytest.mark.parametrize(("code", "status"), [("22001", 422), ("22P05", 422), ("08006", 500)])
async def test_a_value_the_database_refuses_is_explained(authed_client, shop, monkeypatch, code, status):
    from httpx import ASGITransport

    client, _ = authed_client
    client._transport = ASGITransport(app=app, raise_app_exceptions=False)
    fault = type("Refused", (Exception,), {"sqlstate": code})("secret-value")

    async def refuse(*args, **kwargs):
        raise DBAPIError("INSERT", {"name": "secret-value"}, fault)

    monkeypatch.setattr(metrics.metrics_service, "create_metric", refuse)
    res = await client.post(f"/api/sources/{shop.id}/metrics", json={
        "kind": "measure", "name": "orders", "expression": "COUNT(*)",
    })
    assert res.status_code == status and "secret-value" not in res.text


async def test_a_format_that_does_not_fit_its_column(authed_client, shop):
    client, _ = authed_client
    res = await client.post(f"/api/sources/{shop.id}/metrics", json={
        "kind": "measure", "name": "orders", "expression": "COUNT(*)", "format": "x" * 21,
    })
    assert res.status_code == 422
