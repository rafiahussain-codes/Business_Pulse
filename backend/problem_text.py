"""Owner wording for each kind of problem and suggested action."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from backend.plain_text import entity_name, money, percent, plain

Texts = tuple[str, str]


def _p(value: float) -> str:
    return percent(value)


def _and(months: str) -> str:
    return months.replace(" to ", " and ")


def _kept(name: str, now: float, store: float) -> str:
    return f"You keep {now:.1f} of every 100 sold {name}. The store average is {store:.1f}."


def _drop(what: str) -> Callable[[dict[str, Any], str, str], Texts]:
    def write(issue: dict[str, Any], name: str, currency: str) -> Texts:
        now, before = issue["current_value"], issue["previous_value"]
        return (
            f"{what} fell in {name.split(' to ')[-1]}",
            f"{what} went from {money(before, currency)} to {money(now, currency)} between {_and(name)}.",
        )

    return write


def _count_drop(what: str) -> Callable[[dict[str, Any], str, str], Texts]:
    def write(issue: dict[str, Any], name: str, currency: str) -> Texts:
        return (
            f"{what} fell in {name.split(' to ')[-1]}",
            f"{what} went from {issue['previous_value']:,} to {issue['current_value']:,} between {_and(name)}.",
        )

    return write


def _kept_drop(issue: dict[str, Any], name: str, currency: str) -> Texts:
    return (
        "You keep less of each sale",
        f"You now keep {issue['current_value']:.1f} of every 100 sold. Before it was {issue['previous_value']:.1f}.",
    )


def _discounts_up(issue: dict[str, Any], name: str, currency: str) -> Texts:
    now, before = issue["current_value"], issue["previous_value"]
    title = "Discounts have doubled" if before > 0 and 1.9 <= now / before < 2.5 else "Discounts have gone up"
    return title, f"Discounts now take {_p(now)} of your full-price sales. Before it was {_p(before)}."


def _costs_up(issue: dict[str, Any], name: str, currency: str) -> Texts:
    driver = issue["driver"]
    return (
        f"Products cost you {_p(driver['change_pct'])} more",
        f"You pay more for the same products than before. {driver['products_affected']} of "
        f"{driver['products_total']} products cost more to buy.",
    )


def _loses_money(issue: dict[str, Any], name: str, currency: str) -> Texts:
    loss = money(abs(issue["current_value"]), currency)
    return f"You lose money on {name}", f"It cost you {loss} more than it brought in over the whole file."


def _earns_little(preposition: str) -> Callable[[dict[str, Any], str, str], Texts]:
    def write(issue: dict[str, Any], name: str, currency: str) -> Texts:
        where = f"{preposition} {name}"
        return f"You earn too little {where}", _kept(where, issue["current_value"], issue["previous_value"])

    return write


def _more_discounted(issue: dict[str, Any], name: str, currency: str) -> Texts:
    return (
        f"Bigger discounts on {name}",
        f"Discounts take {_p(issue['current_value'])} of its full-price sales. "
        f"The store average is {_p(issue['previous_value'])}.",
    )


def _returns(issue: dict[str, Any], name: str, currency: str) -> Texts:
    return (
        f"Many returns {'of' if issue['business_area'] == 'product' else 'from'} {name}",
        f"{_p(issue['current_value'])} of its orders come back. The store average is {_p(issue['previous_value'])}.",
    )


def _high_discounts(issue: dict[str, Any], name: str, currency: str) -> Texts:
    return "Your discounts are high", f"Discounts take {_p(issue['current_value'])} of your full-price sales."


WORDING: dict[str, Callable[[dict[str, Any], str, str], Texts]] = {
    "Recent Revenue Is Down": lambda i, n, c: (
        "Sales are down",
        f"You sold {money(i['current_value'], c)} a month. Before it was {money(i['previous_value'], c)}.",
    ),
    "Recent Profit Margin Is Down": _kept_drop,
    "Discounts Have Increased": _discounts_up,
    "Product Costs Have Risen": _costs_up,
    "Selling Prices Have Fallen": lambda i, n, c: (
        "Your selling prices have gone down", "The same products now sell at lower prices than before."),
    "Negative Product Profit": _loses_money,
    "Negative Category Profit": _loses_money,
    "Negative Channel Profit": _loses_money,
    "Low Product Profit Margin": _earns_little("on"),
    "Weak Category Profit Margin": _earns_little("on"),
    "Low Channel Profit Margin": _earns_little("through"),
    "High Product Discounts vs Store Average": _more_discounted,
    "High Channel Discounts": _more_discounted,
    "High Product Return Rate vs Store Average": _returns,
    "High Channel Return Rate": _returns,
    "Overall Negative Profit": lambda i, n, c: (
        "Your store is losing money",
        f"Products cost you {money(abs(i['current_value']), c)} more than you sold them for.",
    ),
    "Low Overall Profit Margin": lambda i, n, c: (
        "You keep very little of each sale", f"You keep {i['current_value']:.1f} of every 100 sold."),
    "High Overall Discount Rate": _high_discounts,
    "High Discounts Affecting Profitability": _high_discounts,
    "Overall Revenue Declining": _drop("Sales"),
    "Month-over-Month Revenue Decline": _drop("Sales"),
    "Overall Profit Declining": _drop("Profit"),
    "Month-over-Month Profit Decline": _drop("Profit"),
    "Average Order Value Declining": _drop("The average order"),
    "Profit Margin Declining": _kept_drop,
    "Profit Margin Declining vs Earlier Periods": _kept_drop,
    "Gradual Profit Margin Decline": _kept_drop,
    "Month-over-Month Margin Decline": _kept_drop,
    "Monthly Order Volume Decline": _count_drop("Orders"),
    "Monthly Units Sold Decline": _count_drop("Items sold"),
}


def place(issue: dict[str, Any]) -> str:
    """The product, channel, category or months concerned."""
    entity = issue["affected_entity"]
    # A category such as 'Shoes (Men)' is a name, not a product code with a name.
    if issue["business_area"] == "category":
        return f"the {entity} category"
    return str(entity) if issue["business_area"] == "channel" else entity_name(entity)


def title_and_summary(issue: dict[str, Any], currency: str) -> Texts:
    """Titles start with a capital letter even when the name does not."""
    title, summary = _title_and_summary(issue, currency)
    return title[0].upper() + title[1:], summary


def _title_and_summary(issue: dict[str, Any], currency: str) -> Texts:
    name = place(issue)
    write = WORDING.get(issue["issue_name"])
    if write is None:
        return issue["issue_name"].capitalize(), plain(issue["explanation"].split(" (Not marked")[0], currency)
    return write(issue, name, currency)
