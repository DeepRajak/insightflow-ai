"""What reaches the database, whichever route it came from."""
import json

from sqlalchemy import text

from app.database.session import engine, without_nul


async def test_a_nul_character_never_reaches_the_database():
    # Postgres refuses the whole request. SQLite takes it, so only this test would notice.
    async with engine.begin() as db:
        row = (await db.execute(text("SELECT :a, :b, :c"), {"a": "Caf\x00e", "b": json.dumps({"x": "1\x002"}), "c": 7})).one()
        await db.execute(text("CREATE TABLE IF NOT EXISTS nul_test (v TEXT)"))
        await db.execute(text("INSERT INTO nul_test (v) VALUES (:v)"), [{"v": "a\x00"}, {"v": "b"}])
        many = (await db.execute(text("SELECT v FROM nul_test ORDER BY v"))).scalars().all()
        await db.execute(text("DROP TABLE nul_test"))
    assert tuple(row) == ("Cafe", '{"x": "12"}', 7)
    assert many == ["a", "b"]


def test_only_the_character_is_removed():
    typed = r"a\u0000b"  # a person wrote these six characters
    assert json.loads(without_nul(json.dumps(typed))) == typed
    assert without_nul("é, 日本") == "é, 日本"
    assert without_nul(None) is None
    assert without_nul(b"\x00") == b"\x00"
