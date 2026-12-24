"""A figure has to come from the row its sentence names. Being somewhere in the result is not enough."""
from __future__ import annotations

import pytest

from app.services.ai.belongs import check_sentences
from app.services.ai.wording import keep_supported
from app.services.evidence import Table, unsupported

REGIONS = Table(["region", "revenue", "orders"], [
    ["West", 323584.0, 1204], ["South", 204690.0, 980], ["North", 150000.0, 700], ["East", 101726.0, 410],
])  # 780,000 in total
MONTHS = Table(["month", "region", "revenue"], [
    ["2026-06-01", "West", 3000.0], ["2026-06-01", "East", 2700.0],
    ["2026-07-01", "West", 3100.0], ["2026-07-01", "East", 2790.0],
    ["2026-08-01", "West", 2480.0], ["2026-08-01", "East", 2930.0],
])
SHARES = Table(["product", "share_pct"], [["Mug", 61.5], ["Tent", 24.1], ["Socks", 14.4]])


def wrong(text, table=REGIONS):
    return unsupported(check_sentences(text, [table]))


@pytest.mark.parametrize("text", [
    "West made 323,584 and South made 204,690.",
    "West had the highest revenue, 323,584, followed by South (204,690) and North (150,000).",
    "West and South made 323,584 and 204,690.",
    "West, South and North made 323,584, 204,690 and 150,000 respectively.",
    "West and South made 323,584 and 204,690 from 1,204 and 980 orders.",
    "Revenue was 323,584 in West and 204,690 in the South region.",
    "Revenue ranged from 101,726 in East to 323,584 in West.",
    "Regions made between 101,726 (East) and 323,584 (West).",
    "Regions made between 101,726 and 323,584.",
    "With 323,584, West leads the other regions.",
    "West, ahead of South, made 323,584.",
    "West made 323,584, against 204,690 for South.",
    "West made 323,584 ahead of South at 204,690.",
    "West made 118,894 more than South.",
    "West leads South by 118,894, or 58%.",
    "The gap between West and East is 221,858.",
    "North made 48,274 more than East.",
    "West accounts for 41% of the total, 323,584 of 780,000.",
    "West made 323,584 of the 780,000.",
    "Together, West and South made 528,274, which is 68% of the total.",
    "The total was 780,000, and West had the most.",
    "The average region made 195,000, while West made 323,584.",
    "West had 1,204 orders and 323,584 in revenue.",
    "West made about 324,000 and South about 205,000.",
    "West made 3.2 times as much as East.",
    "Four regions sold 780,000 in total.",
])
def test_correct_sentences_are_kept(text):
    assert wrong(text) == []


@pytest.mark.parametrize("text", [
    "West made 204,690 and South made 323,584.",
    "West had the highest revenue, 204,690, followed by South (323,584).",
    "West and South made 204,690 and 323,584.",
    "West, South and North made 323,584, 150,000 and 204,690 respectively.",
    "Revenue was 204,690 in West and 323,584 in the South region.",
    "Revenue ranged from 323,584 in East to 101,726 in West.",
    "Regions made between 323,584 (East) and 101,726 (West).",
    "West made 204,690, against 323,584 for South.",
    "North leads East by 118,894.",
    "South accounts for 41% of the total.",
    "West made 780,000.",
    "West had 980 orders.",
    "East made 3.2 times as much as South.",
])
def test_a_figure_beside_the_wrong_name_is_refused(text):
    assert wrong(text)


@pytest.mark.parametrize("text", [
    "In July 2026, West made 3,100 and East made 2,790.",
    "West made 3,100 in July 2026, up from 3,000 in June.",
    "West rose from 3,000 in June 2026 to 3,100 in July 2026, up 3.3%.",
    "West fell from 3,100 in July to 2,480 in August, a drop of 620 or 20%.",
    "West's best month was July 2026, at 3,100, and East's was August 2026, at 2,930.",
    "East overtook West in August 2026, with 2,930 against 2,480.",
    "Together they made 5,890 in July 2026.",
    "West accounted for 53% of July 2026.",
])
def test_two_kinds_of_names_at_once(text):
    assert wrong(text, MONTHS) == []


@pytest.mark.parametrize("text", [
    "In July 2026, West made 2,790 and East made 3,100.",
    "West made 3,000 in July 2026, up from 3,100 in June.",
    "West's best month was August 2026, at 3,100.",
    "West rose from 2,700 in June 2026 to 2,790 in July 2026.",
])
def test_the_right_place_in_the_wrong_month_is_refused(text):
    assert wrong(text, MONTHS)


def test_percentages():
    assert wrong("Mug accounts for 61.5% of sales, Tent for 24.1%.", SHARES) == []
    assert wrong("Mug and Tent together account for 85.6%.", SHARES) == []
    assert wrong("Mug leads Tent by 37.4 points.", SHARES) == []
    assert wrong("Mug accounts for 24.1% of sales, Tent for 61.5%.", SHARES)


def test_names_that_are_words_or_hold_each_other():
    table = Table(["type", "orders"], [["New", 640], ["Returning", 980], ["New Business", 120]])
    assert wrong("New customers placed 640 orders and Returning ones 980. A new high of 980.", table) == []
    assert wrong("New Business brought 120 orders.", table) == []
    assert wrong("New Business brought 640 orders.", table)


def test_a_swapped_first_sentence_leaves_the_rule_made_one():
    assert keep_supported("West made 204,690 and South made 323,584. East made 101,726.", [REGIONS]) is None
    assert keep_supported("West leads. South made 323,584. East made 101,726.", [REGIONS]) == "West leads. East made 101,726."


def test_a_result_without_names_is_checked_as_before():
    table = Table(["a", "b"], [[1200, 3400.5]])
    assert wrong("It went from 1,200 to 3,401.", table) == [] and wrong("It was 77,777.", table) == ["77,777"]
