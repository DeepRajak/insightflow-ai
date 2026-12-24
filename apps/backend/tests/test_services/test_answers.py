"""Answers are written from results, checked against them, and graded by what was checked."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import event

from app.models import User
from app.models.query import Query
from app.services import query_service
from app.services.ai import answer_cache, budget
from app.services.ai.service import run_ai_query

SQL = 'SELECT "region", SUM("revenue") AS revenue FROM data GROUP BY 1 ORDER BY 2 DESC'
# Two figures for each region: more than the rules can put into a sentence, so a model has to.
RICH = 'SELECT "region", SUM("revenue") AS revenue, COUNT(*) AS orders FROM data GROUP BY 1 ORDER BY 2 DESC'


def plan(sql=SQL, **extra):
    return {
        "can_answer": True, "reason": "", "sql": sql, "chart_type": "bar", "x_column": "region",
        "y_column": "revenue", "color_column": "", "title": "Revenue by region", "measure": "revenue",
        "assumptions": [], "followups": ["By product?"], **extra,
    }


async def ask(db, user, ds, question="Revenue by region?", history=(), **options):
    return await run_ai_query(
        db=db, user=user, dataset=ds, question=question, conversation_history=list(history), **options
    )


async def test_answer_is_written_after_the_query_runs(db, test_user, shop, fake_ai):
    fake_ai.replies = [plan(RICH), "Four regions sold similar amounts."]
    a = await ask(db, test_user, shop)
    assert a.insight == "Four regions sold similar amounts." and a.evidence["written_by"] == "fake-model"
    assert len(a.result_data["rows"]) == 4
    assert a.evidence["grade"] == "checked"
    assert str(int(a.result_data["rows"][0][1])) in fake_ai.requests[1].user_prompt


async def test_a_simple_answer_takes_one_call(db, test_user, shop, fake_ai):
    fake_ai.replies = [plan()]
    a = await ask(db, test_user, shop)
    region, amount = a.result_data["rows"][0]
    assert a.insight.startswith(f"{region} has the highest revenue, ")
    assert f"{amount:,.0f}" in a.insight
    assert (len(fake_ai.requests), a.evidence["written_by"], a.evidence["grade"]) == (1, "rules", "checked")
    assert a.evidence["claims"] and all(c["supported"] for c in a.evidence["claims"])


async def test_invented_figure_is_never_shown(db, test_user, shop, fake_ai):
    fake_ai.replies = [plan(RICH), "West made 999,999."]
    a = await ask(db, test_user, shop)
    assert "999,999" not in a.insight and "999,999" in str(a.evidence["checks"])
    assert a.evidence["grade"] == "checked"  # what is shown was found in the result
    assert a.evidence["written_by"] == "rules"
    assert len(fake_ai.requests) == 2  # a second draft would double the wait


async def test_only_the_sentence_with_the_invented_figure_goes(db, test_user, shop, fake_ai):
    fake_ai.replies = [plan(RICH), "West sold the most. It made 999,999. The rest are close together."]
    a = await ask(db, test_user, shop)
    assert a.insight == "West sold the most. The rest are close together."
    assert a.evidence["grade"] == "checked" and "999,999" in str(a.evidence["checks"])


async def test_a_caption_never_mentions_rows_or_the_query(db, test_user, shop, fake_ai):
    fake_ai.replies = [plan(RICH), "West sold the most. The query returned 4 rows."]
    assert (await ask(db, test_user, shop)).insight == "West sold the most."


async def test_a_busy_model_leaves_a_plain_answer(db, test_user, shop, fake_ai):
    fake_ai.replies = [plan(RICH)]  # and nobody to word it
    a = await ask(db, test_user, shop)
    assert a.insight.endswith("The table has the rest.") and a.evidence["written_by"] == "rules"


async def test_staged_answer_comes_first_and_is_worded_once(db, test_user, shop, fake_ai):
    from app.services.ai.service import finish_wording

    fake_ai.replies = [plan(RICH), "Four regions sold similar amounts."]
    first = await ask(db, test_user, shop, staged=True)
    assert len(fake_ai.requests) == 1 and len(first.result_data["rows"]) == 4
    assert first.evidence["wording"] == "pending" and first.insight
    final = await finish_wording(db, shop, first.query_id)
    assert final.insight == "Four regions sold similar amounts." and "wording" not in final.evidence
    assert final.result_data == first.result_data and final.query_id == first.query_id
    assert [c["label"] for c in final.evidence["checks"]].count("Figures") == 1
    again = await finish_wording(db, shop, first.query_id)
    assert again.insight == final.insight and len(fake_ai.requests) == 2


async def test_staged_answer_with_a_simple_shape_is_final(db, test_user, shop, fake_ai):
    fake_ai.replies = [plan()]
    assert "wording" not in (await ask(db, test_user, shop, staged=True)).evidence


async def test_rows_that_cannot_be_loaded_are_not_blamed_on_the_sql(db, test_user, shop, fake_ai, monkeypatch):
    async def gone(*args, **kwargs):
        raise query_service.DataUnavailable("The file behind this dataset cannot be read.")

    monkeypatch.setattr(query_service, "run_untrusted_sql", gone)
    fake_ai.replies = [plan()] * 3
    with pytest.raises(query_service.DataUnavailable):
        await ask(db, test_user, shop)
    assert len(fake_ai.requests) == 1


async def test_a_used_up_day_stops_new_questions_only(db, test_user, shop, fake_ai, monkeypatch):
    from app.config import settings

    shop.last_refreshed = datetime.now(UTC) - timedelta(minutes=1)
    fake_ai.replies = [plan()]
    await ask(db, test_user, shop)
    monkeypatch.setattr(settings, "WORKSPACE_DAILY_AI_CEILING", 1)
    assert (await ask(db, test_user, shop)).cache_hit
    with pytest.raises(HTTPException) as err:
        await ask(db, test_user, shop, "Orders by region?")
    assert (err.value.status_code, err.value.detail) == (429, budget.USED_UP)


async def test_comparing_questions_does_not_load_their_results(db, test_user, shop, fake_ai, test_engine):
    shop.last_refreshed = datetime.now(UTC) - timedelta(minutes=1)
    fake_ai.replies = [plan(), plan()]
    await ask(db, test_user, shop, "Revenue by region?")
    seen = []
    event.listen(test_engine.sync_engine, "before_cursor_execute", lambda *a: seen.append(a[2]))
    await ask(db, test_user, shop, "Orders by product?")
    assert not [s for s in seen if s.startswith("SELECT") and "result_data" in s]


async def test_a_reused_answer_joins_the_persons_own_questions(db, test_user, shop, fake_ai):
    shop.last_refreshed = datetime.now(UTC) - timedelta(minutes=1)
    fake_ai.replies = [plan()]
    first = await ask(db, test_user, shop)
    other = User(name="Sam", email="sam@example.com", provider="email")
    db.add(other)
    await db.commit()
    again = await ask(db, other, shop)
    assert again.cache_hit and again.insight == first.insight and again.query_id != first.query_id
    assert [q.id for q in await answer_cache.asked_by(db, other.id, shop.id)] == [again.query_id]
    assert (await db.get(Query, again.query_id)).cache_hit


async def test_broken_sql_is_repaired(db, test_user, shop, fake_ai):
    fake_ai.replies = [plan('SELECT "nope" FROM data'), plan()]
    a = await ask(db, test_user, shop)
    assert a.evidence["attempts"] == 2
    assert "nope" in fake_ai.requests[1].user_prompt


async def test_gives_up_with_a_clear_message(db, test_user, shop, fake_ai):
    fake_ai.replies = [plan('SELECT "nope" FROM data')] * 3
    with pytest.raises(HTTPException) as err:
        await ask(db, test_user, shop)
    assert err.value.status_code == 422


async def test_says_when_the_data_cannot_answer(db, test_user, shop, fake_ai):
    fake_ai.replies = [plan("", can_answer=False, reason="There is no profit column.")]
    a = await ask(db, test_user, shop, "What was our profit margin?")
    assert a.insight == "There is no profit column."
    assert a.evidence["grade"] == "unanswered"


async def test_same_question_is_free_but_a_new_month_is_not(db, test_user, shop, fake_ai):
    # SQLite stores created_at to the second, so move the load clearly before the question.
    shop.last_refreshed = datetime.now(UTC) - timedelta(minutes=1)
    fake_ai.replies = [plan()]
    await ask(db, test_user, shop, "Show me revenue by region")
    assert (await ask(db, test_user, shop, "what is the revenue by region?")).cache_hit
    assert not answer_cache.same_question("revenue in March", "revenue in May")
    assert not answer_cache.same_question("A over B", "B over A")


async def test_follow_up_never_uses_the_cache(db, test_user, shop, fake_ai):
    fake_ai.replies = [plan(), plan()]
    await ask(db, test_user, shop, "and by region?")
    again = await ask(db, test_user, shop, "and by region?", history=[{"role": "user", "content": "Revenue?"}])
    assert not again.cache_hit


async def test_why_questions_offer_an_investigation(db, test_user, shop, fake_ai):
    fake_ai.replies = [plan()]
    assert (await ask(db, test_user, shop, "Why did revenue drop?")).suggest_investigation


async def test_provider_down_is_a_503(db, test_user, shop):
    with pytest.raises(HTTPException) as err:
        await ask(db, test_user, shop)
    assert err.value.status_code == 503
