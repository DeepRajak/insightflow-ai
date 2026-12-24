"""Figures in a sentence are traced back to the result they came from."""
from __future__ import annotations

import pytest

from app.services.evidence import Table, check_text, extract_claims, tidy_figures, unsupported

REGIONS = Table(["region", "revenue"], [["West", 48200.0], ["North", 30100.0], ["South", 21700.0]])


def wrong(text: str, *tables: Table) -> list[str]:
    return unsupported(check_text(text, list(tables or (REGIONS,))))


@pytest.mark.parametrize("text", [
    "West leads with 48,200.",
    "West leads with $48.2k, ahead of North at $30,100.",
    "Total revenue was 100,000 across 3 regions.",
    "West made up 48.2% of revenue.",
    "West is 60.1% ahead of North.",
    "Around 50k came from West.",
])
def test_true_statements_pass(text):
    assert wrong(text) == []


@pytest.mark.parametrize("text,bad", [
    ("West leads with 48,900.", ["48,900"]),
    ("West made up 52% of revenue.", ["52%"]),
    ("Revenue was $1.2 million.", ["$1.2 million"]),
    ("North grew 14.5%.", ["14.5%"]),
])
def test_invented_figures_are_caught(text, bad):
    assert wrong(text) == bad


def test_a_percentage_is_not_matched_by_a_plain_number():
    table = Table(["region", "orders"], [["West", 37], ["North", 41]])
    assert wrong("Orders rose 37%.", table) == ["37%"]


def test_dates_ranks_and_names_are_not_figures():
    text = (
        "In March 2026, the week of 27 July 2026 and Q3 were busy; the top 5 of 2025 "
        "and order A1500 on 2026-03-14 came 2nd."
    )
    assert extract_claims(text) == []


def test_change_between_two_columns():
    table = Table(["current", "baseline"], [[39600.0, 48200.0]])
    assert wrong("Revenue fell 17.8%, from 48,200 to 39,600, a drop of 8,600.", table) == []
    assert wrong("Revenue fell 21.7%.", table) == []  # relative to the other side
    assert wrong("Revenue fell 25%.", table) == ["25%"]


def test_exact_tables_do_not_allow_sums():
    exact = Table(REGIONS.columns, REGIONS.rows, derive=False)
    assert wrong("Total revenue was 100,000.", exact) == ["100,000"]


def test_tidy_figures_leaves_years_codes_and_formatted_numbers_alone():
    assert tidy_figures("Sold 424268.1 and 12500 in 2026.") == "Sold 424,268 and 12,500 in 2026."
    same = "On 2026-03-14, SO-10001 made 1,234.50 and 0.12345 from zip 02139."
    assert tidy_figures(same) == same
