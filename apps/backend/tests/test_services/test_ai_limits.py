"""What happens when a model refuses, stalls or runs out, and how calls are counted. No real model, no real waiting."""
from __future__ import annotations

import asyncio
import uuid
from types import SimpleNamespace

import httpx
import pytest
import redis.asyncio as redis_lib
from fastapi import HTTPException

from app.config import settings
from app.services.ai import budget, router
from app.services.ai.base import BUSY, AIBusy, LLMError, LLMRequest, LLMResponse
from app.services.ai.gemini_provider import _error
from tests.test_services.test_answers import ask, plan

CHAIN = router.provider_chain  # conftest swaps it out for each test
HANGS = object()
WS = uuid.uuid4()


class Model:
    """Does what the script says: raise an error, never answer, or reply."""

    def __init__(self, name, *script):
        self.name, self.script, self.calls = name, list(script), 0

    async def complete(self, req):
        self.calls += 1
        step = self.script.pop(0) if self.script else "ok"
        if step is HANGS:
            await asyncio.Event().wait()
        if isinstance(step, Exception):
            raise step
        return LLMResponse(str(step), step if isinstance(step, dict) else None, 1, 1, False, self.name)


@pytest.fixture
def clock(monkeypatch):
    """Waiting takes no time and is written down."""
    now = SimpleNamespace(time=1000.0, waited=0.0)

    async def sleep(seconds, *args):
        now.time += seconds
        now.waited += seconds

    fake = SimpleNamespace(monotonic=lambda: now.time)
    monkeypatch.setattr(router, "time", fake)
    monkeypatch.setattr(budget, "time", fake)
    monkeypatch.setattr(asyncio, "sleep", sleep)
    return now


@pytest.fixture
def models(monkeypatch, clock):
    monkeypatch.setattr(router, "provider_chain", CHAIN)
    for state in (router._resting, router._refused):
        state.clear()

    def use(main, backup=None):
        monkeypatch.setattr(router, "_REGISTRY", {
            settings.LLM_DEFAULT_PROVIDER: main, **({"gemini-fallback": backup} if backup else {}),
        })
        return main, backup

    yield use
    for state in (router._resting, router._refused):
        state.clear()


async def call(kind="plan"):
    return (await router.complete_with_failover(LLMRequest("s", "u"), kind=kind)).provider


async def test_an_overloaded_model_hands_over_at_once(models, clock):
    main, backup = models(Model("main", LLMError("overloaded", status=503)), Model("backup"))
    assert await call() == "backup"
    assert (main.calls, backup.calls, clock.waited) == (1, 1, 0)


async def test_a_refusal_is_retried_once_after_the_time_it_names(models, clock):
    main, _ = models(Model("main", LLMError("slow down", status=429, retry_after=5)))
    assert await call() == "main"
    assert main.calls == 2 and 5 <= clock.waited < 7


async def test_no_retry_when_the_time_it_names_is_too_long(models, clock):
    main, _ = models(Model("main", LLMError("slow down", status=429, retry_after=600)))
    for _ in range(2):
        with pytest.raises(AIBusy, match=BUSY):
            await call()
    assert main.calls == 1 and clock.waited < 5
    clock.time += 600
    assert await call() == "main"


async def test_a_refusing_model_is_left_alone_while_the_other_answers(models, clock):
    main, backup = models(Model("main", LLMError("slow down", status=429, retry_after=40)), Model("backup"))
    assert [await call() for _ in range(3)] == ["backup"] * 3
    assert main.calls == 1
    clock.time += 41
    assert await call() == "main"


async def test_a_slow_model_goes_to_the_back_for_a_while(models, clock, monkeypatch):
    monkeypatch.setitem(router._PATIENCE, "plan", router.Patience(12, 0.05, 30, waiting=True))
    main, backup = models(Model("main", HANGS), Model("backup"))
    assert await call() == "backup"
    assert await call() == "backup" and main.calls == 1
    clock.time += 31
    assert await call() == "main"


async def test_nobody_answers_in_time(models, monkeypatch):
    monkeypatch.setitem(router._PATIENCE, "plan", router.Patience(12, 0.05, 30, waiting=True))
    models(Model("main", HANGS), Model("backup", HANGS))
    with pytest.raises(AIBusy, match=BUSY):
        await call()


async def test_a_broken_request_is_not_called_busy(models):
    main, backup = models(Model("main", LLMError("bad schema", status=400)), Model("backup", LLMError("bad schema", status=400)))
    with pytest.raises(LLMError):
        await call()
    assert (main.calls, backup.calls) == (1, 1)


@pytest.mark.parametrize(("body", "headers", "expected"), [
    ({"error": {"message": "x", "details": [{"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "34s"}]}}, {}, 34),
    ({"error": {"message": "x"}}, {"Retry-After": "7"}, 7),
    ({"error": {"message": "x"}}, {}, None),
    # The day's allowance is gone, so the few seconds sent with it are no help.
    ({"error": {"message": "x", "details": [
        {"violations": [{"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"}]}, {"retryDelay": "3s"},
    ]}}, {}, 3600),
])
def test_the_wait_is_read_from_the_refusal(body, headers, expected):
    error = _error("main", httpx.Response(429, json=body, headers=headers))
    assert (error.status, error.retry_after) == (429, expected)


async def test_calls_per_minute(clock, monkeypatch):
    monkeypatch.setattr(settings, "AI_CALLS_PER_MINUTE", 5)
    for _ in range(2):
        await budget.slot("m", patience=0, waiting=False)
    with pytest.raises(AIBusy):  # the last three are for people who are waiting
        await budget.slot("m", patience=0, waiting=False)
    for _ in range(3):
        await budget.slot("m", patience=0, waiting=True)
    with pytest.raises(AIBusy):
        await budget.slot("m", patience=30, waiting=True)
    assert clock.waited == 0  # it does not wait for a slot that will not come in time
    await budget.slot("other", patience=0, waiting=True)  # each model has its own allowance
    await budget.slot("m", patience=61, waiting=True)
    assert 59 < clock.waited < 61


async def test_a_full_minute_moves_on_to_the_other_model(models, monkeypatch):
    monkeypatch.setattr(settings, "AI_CALLS_PER_MINUTE", 1)
    models(Model("main"), Model("backup"))
    assert [await call(), await call()] == ["main", "backup"]


async def test_every_try_counts_and_the_day_ends(models, db, monkeypatch):
    budget.charge_to(WS)
    main, backup = models(Model("main", LLMError("overloaded", status=503)), Model("backup"))
    await call()
    assert await budget.used_today(db, WS) == 2
    monkeypatch.setattr(settings, "WORKSPACE_DAILY_AI_CEILING", 2)
    assert not await budget.has_budget(db, WS)
    with pytest.raises(budget.UsedUp, match="This workspace"):
        await call()
    assert (main.calls, backup.calls) == (1, 1)


async def test_the_app_has_a_day_limit_of_its_own(models, monkeypatch):
    monkeypatch.setattr(settings, "APP_DAILY_AI_CEILING", 2)
    main, _ = models(Model("main"))
    for workspace in (uuid.uuid4(), uuid.uuid4()):
        budget.charge_to(workspace)
        await call()
    budget.charge_to(uuid.uuid4())
    with pytest.raises(budget.UsedUp, match="InsightFlow has used"):
        await call()
    assert main.calls == 2


async def test_a_workspace_that_is_done_leaves_the_rest_to_others(models, monkeypatch):
    monkeypatch.setattr(settings, "WORKSPACE_DAILY_AI_CEILING", 2)
    monkeypatch.setattr(settings, "APP_DAILY_AI_CEILING", 3)
    monkeypatch.setattr(settings, "AI_CALLS_PER_MINUTE", 5)
    main, _ = models(Model("main"))
    budget.charge_to(WS)
    for _ in range(2):
        await call()
    for _ in range(5):
        with pytest.raises(budget.UsedUp, match="This workspace"):
            await call()
    assert len(budget._recent["main"]) == 2  # nor did it take anyone's turn this minute
    budget.charge_to(uuid.uuid4())
    assert await call() == "main" and main.calls == 3


async def test_a_call_that_was_never_made_does_not_count(models, db, monkeypatch):
    monkeypatch.setattr(settings, "AI_CALLS_PER_MINUTE", 1)
    main, _ = models(Model("main"))
    budget.charge_to(WS)
    await call()
    with pytest.raises(AIBusy):  # no turn comes free in time
        await call()
    assert main.calls == 1 and await budget.used_today(db, WS) == 1 == budget._memory[budget._key("app")]


async def test_a_call_that_failed_was_still_used(models, db):
    main, _ = models(Model("main", LLMError("bad schema", status=400)))
    budget.charge_to(WS)
    with pytest.raises(LLMError):
        await call()
    assert main.calls == 1 and await budget.used_today(db, WS) == 1


async def test_waiting_for_a_turn_leaves_time_for_the_call(models, clock, monkeypatch):
    """A model that is given no time to answer is not slow."""
    monkeypatch.setitem(router._PATIENCE, "plan", router.Patience(30, 15, 30, waiting=True))
    main, _ = models(Model("main"))
    router._refused["main"] = clock.time + 28.5
    with pytest.raises(AIBusy):
        await call()
    assert main.calls == 0 and not router._resting and clock.waited < 5


class FakeRedis:
    """Enough of one for the counts."""

    def __init__(self, error=None):
        self.values, self.error, self.tries = {}, error, 0

    def pipeline(self, transaction):
        steps, store = [], self

        class Pipe:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *exc):
                return None

            def incrby(self, key, n):
                steps.append(lambda: store.values.update({key: store.values.get(key, 0) + n}) or store.values[key])

            def expire(self, key, seconds):
                steps.append(lambda: True)

            def get(self, key):
                steps.append(lambda: store.values.get(key))

            async def execute(self):
                store.tries += 1
                if store.error:
                    raise store.error
                return [step() for step in steps]

        return Pipe()


async def test_the_count_is_kept_in_redis(models, db, monkeypatch):
    store = FakeRedis()
    monkeypatch.setattr(settings, "REDIS_URL", "redis://cache:6379")
    monkeypatch.setattr(redis_lib, "from_url", lambda *a, **k: store)
    monkeypatch.setattr(budget, "_redis", None)
    monkeypatch.setattr(budget, "_redis_down_until", 0.0)
    budget.charge_to(WS)
    models(Model("main"))
    await call()
    budget.reset()  # a restart forgets what was in memory
    assert await budget.used_today(db, WS) == 1


async def test_counting_goes_on_without_redis(models, db, clock, monkeypatch):
    store = FakeRedis(redis_lib.ConnectionError("down"))
    monkeypatch.setattr(settings, "REDIS_URL", "redis://cache:6379")
    monkeypatch.setattr(redis_lib, "from_url", lambda *a, **k: store)
    monkeypatch.setattr(budget, "_redis", None)
    monkeypatch.setattr(budget, "_redis_down_until", 0.0)
    budget.charge_to(WS)
    models(Model("main"))
    for _ in range(3):
        await call()
    assert await budget.used_today(db, WS) == 3
    assert store.tries == 1  # asked again after a minute, not before every call


async def test_after_a_restart_the_stored_questions_still_count(db, test_user, shop, fake_ai):
    fake_ai.replies = [plan()]
    await ask(db, test_user, shop)
    budget.reset()
    assert await budget.used_today(db, shop.workspace_id) == 1


async def test_reading_a_dataset_counts_too(db, fake_ai, load):
    from tests.data.shop import shop_frame

    ds = await load(shop_frame())
    assert len(fake_ai.requests) >= 2  # drafted measures and a summary
    assert await budget.used_today(db, ds.workspace_id) == len(fake_ai.requests)


async def test_what_the_person_is_told(db, test_user, shop, models, monkeypatch):
    models(Model("main", LLMError("slow down", status=429, retry_after=600)))
    with pytest.raises(HTTPException) as busy:
        await ask(db, test_user, shop)
    assert (busy.value.status_code, busy.value.detail) == (503, BUSY)
    monkeypatch.setattr(settings, "APP_DAILY_AI_CEILING", 0)
    router._refused.clear()
    with pytest.raises(HTTPException) as done:
        await ask(db, test_user, shop)
    assert (done.value.status_code, done.value.detail) == (429, budget.APP_USED_UP)
