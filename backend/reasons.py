"""Rewrites the likely reasons found by the root cause step in short, plain sentences."""

from __future__ import annotations

import re

from backend.plain_text import percent, plain

NOT_KNOWN = "Your sales file does not show why."
_NUMBER = r"[-+]?(\d+(?:\.\d+)?)"

# The first pattern that matches is used. {0} is the figure from the agent, never a new one.
_RULES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(pattern), wording)
    for pattern, wording in (
        (r"Insufficient data", NOT_KNOWN),
        (rf"Discounts lowered the margin by {_NUMBER}", "Discounts took {0} points off your profit margin."),
        (rf"Product costs lowered the margin by {_NUMBER}", "Higher costs took {0} points off your profit margin."),
        (rf"Selling prices lowered the margin by {_NUMBER}", "Lower prices took {0} points off your profit margin."),
        (rf"different mix of products lowered the margin by {_NUMBER}",
         "Customers bought more of the products that earn less. This took {0} points off your profit margin."),
        (rf"Fewer units were sold \({_NUMBER}%", "You sold {0}% fewer items."),
        (rf"Less money was received per unit \({_NUMBER}%", "You received {0}% less for each item."),
        (rf"Lower sales quantity \({_NUMBER}%", "You sold {0}% fewer items."),
        (rf"Lower average selling prices \({_NUMBER}%", "The same products sold at {0}% lower prices."),
        (rf"Higher unit costs \({_NUMBER}%", "The same products cost you {0}% more to buy."),
        (rf"Increased discounting \({_NUMBER} pts", "Discounts went up by {0} points."),
        (rf"Higher discount deductions \({_NUMBER}%", "You gave {0}% more in discounts."),
        (rf"spread across multiple products \({_NUMBER}", "The drop is spread over {0} products."),
        (r"Unit cost exceeds net selling price", "You pay more for it than customers pay you after discounts."),
        (rf"High unit cost relative to selling price \({_NUMBER}%", "Its cost is {0}% of its price."),
        (rf"High discount level \({_NUMBER}%", "Discounts take {0}% of its full-price sales."),
        (rf"It costs more to buy .*?{_NUMBER}% of the list price, compared with {_NUMBER}%",
         "Its cost is {0}% of its list price. Across the store it is {1}%."),
        (rf"It is discounted more: {_NUMBER}% of sales, compared with {_NUMBER}%",
         "It is discounted more: {0}% against {1}% across the store."),
    )
]
_ONE_PRODUCT = re.compile(rf"concentrated in a single product: (.+) \({_NUMBER}% share")


def plain_reason(text: str, currency: str) -> str:
    one = _ONE_PRODUCT.search(text)
    if one:
        name = plain(one[1], currency)
        # A share above 100% means other products grew, which only confuses as a figure.
        share = f", {percent(float(one[2]))} of it" if float(one[2]) <= 100 else ""
        return f"Most of the drop comes from one product: {name}{share}."
    for pattern, wording in _RULES:
        match = pattern.search(text)
        if match:
            return wording.format(*(f"{float(number):.1f}".removesuffix(".0") for number in match.groups()))
    return plain(text, currency)
