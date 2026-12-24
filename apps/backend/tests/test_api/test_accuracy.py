"""The live test is open to anyone, so check that it is safe to leave open."""

import pytest

from app.api import accuracy
from app.database.session import get_db
from app.main import app
from app.services import planted, sample_data


@pytest.fixture
def no_database():
    """Any use of the database from this route is an error."""
    def refuse():
        raise AssertionError("the public test touched the database")

    before = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = refuse
    yield
    if before:
        app.dependency_overrides[get_db] = before
    else:
        app.dependency_overrides.pop(get_db, None)


async def test_a_visitor_hides_a_change_and_sees_it_found(anon_client, no_database, monkeypatch):
    monkeypatch.setattr(accuracy.secrets, "randbelow", lambda _: 20)
    res = await anon_client.post("/api/accuracy/try", json={"region": "West", "product": "Trail Pack", "change_pct": -80})
    assert res.status_code == 200
    body = res.json()
    assert body["outcome"] == "found"
    assert body["result"]["evidence"] and body["result"]["story"]["headline"]
    assert body["share_of_sales"] == pytest.approx(planted.weight(sample_data.Change("West", "Trail Pack", 0.2)))


async def test_a_visitor_can_hide_nothing(anon_client, no_database):
    body = (await anon_client.post("/api/accuracy/try", json={"change_pct": 0})).json()
    assert body["outcome"] in ("quiet", "false_alarm") and body["share_of_sales"] == 0


@pytest.mark.parametrize("sent", [
    {"region": "West' OR 1=1 --", "change_pct": -50},
    {"product": "Anything", "change_pct": -50},
    {"region": "West", "change_pct": -500},
    {"region": "West"},
])
async def test_only_listed_names_and_sizes_are_accepted(anon_client, no_database, sent):
    assert (await anon_client.post("/api/accuracy/try", json=sent)).status_code == 422


def test_every_name_it_accepts_is_in_the_shop():
    fields = accuracy.Hidden.model_json_schema()["properties"]
    for name, sold in (("region", sample_data.REGIONS), ("product", sample_data.PRODUCTS)):
        assert next(o["enum"] for o in fields[name]["anyOf"] if "enum" in o) == list(sold)
