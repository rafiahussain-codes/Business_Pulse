"""Agent wording rewritten for shop owners."""

from __future__ import annotations

import pytest

from backend.plain_text import entity_name, month_range, percent, plain
from backend.problem_text import place, title_and_summary
from backend.reasons import NOT_KNOWN, plain_reason


def test_plain_text_helpers() -> None:
    assert percent(16.0) == "16%"
    assert month_range(["2026-09", "2026-10", "2026-11"]) == "Sep to Nov 2026"
    assert month_range(["2025-12", "2026-01"]) == "Dec 2025 to Jan 2026"
    assert entity_name("P13 (Winter Jacket)") == "Winter Jacket"
    assert plain("P13 (Winter Jacket) made 1,234.50 PKR in 2026-03.", "PKR") == "Winter Jacket made PKR 1,234 in Mar 2026."


@pytest.mark.parametrize(
    ("agent_text", "expected"),
    [
        ("Insufficient data to determine.", NOT_KNOWN),
        ("Discounts lowered the margin by 5.7 points.", "Discounts took 5.7 points off your profit margin."),
        ("Fewer units were sold (-12.4%).", "You sold 12.4% fewer items."),
        (
            "Decline is concentrated in a single product: P-1 (Mug) (192.75% share of decline).",
            "Most of the drop comes from one product: Mug.",
        ),
        ("Something new in 2026-03.", "Something new in Mar 2026."),
    ],
)
def test_reasons(agent_text: str, expected: str) -> None:
    assert plain_reason(agent_text, "PKR") == expected


def test_category_names_with_brackets_are_kept() -> None:
    assert place({"business_area": "category", "affected_entity": "Shoes (Men)"}) == "the Shoes (Men) category"


def test_unknown_problem_falls_back_to_the_agent_text() -> None:
    issue = {
        "issue_name": "Brand New Check", "business_area": "overall", "affected_entity": "2026-01 -> 2026-02",
        "explanation": "Sales fell in 2026-02 to 500.00 PKR.",
    }
    assert title_and_summary(issue, "PKR") == ("Brand new check", "Sales fell in Feb 2026 to PKR 500.")
