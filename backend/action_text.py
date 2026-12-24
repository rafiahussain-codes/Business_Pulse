"""Owner wording for each suggested action: steps, the decision to write down and what to try."""

from __future__ import annotations

from typing import Any, TypedDict

from backend.plain_text import percent

SAME_QUANTITY = "The amount assumes you sell the same number of items."


class Action(TypedDict, total=False):
    steps: list[str]
    decision: str
    goal: str  # A decision measure from backend/decisions.py.
    changes: dict[str, float]  # Slider changes for the What if page.
    assumes: str


def _target(issue: dict[str, Any], name: str) -> str:
    return name if issue["business_area"] in ("product", "category", "channel") else ""


def describe_action(issue: dict[str, Any], action_type: str, name: str) -> Action:
    target = _target(issue, name)
    on = f" on {target}" if target else ""
    match action_type:
        case "roll_back_discounts":
            now, before = issue["current_value"], issue["previous_value"]
            return {
                "steps": [
                    "List the offers you added in this period.",
                    "End the ones that did not bring extra orders.",
                    "Swap store-wide discounts for a minimum-spend offer.",
                ],
                "decision": f"Bring discounts back to about {percent(before)} of sales",
                "goal": "profit",
                "changes": {"discount": round((before / now - 1) * 100)},
            }
        case "offset_cost_increase":
            change = issue["driver"]["change_pct"]
            return {
                "steps": [
                    "Ask your suppliers why, and get one more quote.",
                    "If costs stay high, raise prices on your best sellers in small steps.",
                    "Check sales after two weeks before you change more.",
                ],
                "decision": "Get a lower buying cost",
                "goal": "profit",
                "changes": {"cost": round((1 / (1 + change / 100) - 1) * 100)},
            }
        case "restore_pricing":
            return {
                "steps": [
                    "Check whether the lower prices were planned.",
                    "Put prices back on products that did not sell more after the cut.",
                ],
                "decision": "Put selling prices back up",
                "goal": "profit",
                "changes": {"price": 5},
            }
        case "reduce_returns":
            return {
                "steps": [
                    "Ask the last 10 customers who returned an order for the reason.",
                    "Compare the listing with the real item: size guide, photos, colour and delivery time.",
                    "Fix the most common reason first, then check returns again after a month.",
                ],
                "decision": f"Bring down returns{' from ' + target if target else ''}",
                "goal": "sales",
            }
        case "reprice_or_cut_discount":
            return {
                "steps": [
                    f"Check the buying cost and the selling price{on} today.",
                    "Try a 10% higher price and half the discount.",
                    "Stop selling it if it still loses money.",
                ],
                "decision": f"Raise the price and halve the discount{on}",
                "goal": "profit",
                "changes": {"price": 10, "discount": -50},
            }
        case "reduce_discounts":
            cut = 50 if "discount" in issue["issue_name"].lower() else 30
            return {
                "steps": [f"Cut discounts{on} by up to {cut}%.", "Offer discounts only above a minimum spend."],
                "decision": f"Cut discounts{on} by {cut}%",
                "goal": "profit",
                "changes": {"discount": -cut},
            }
        case "improve_margin" | "recover_profit":
            return {
                "steps": [f"Try a 5% higher price{on}.", "Ask for a lower buying cost on the items that cost most."],
                "decision": f"Raise the price{on} by 5%",
                "goal": "kept",
                "changes": {"price": 5},
            }
        case "reduce_unit_cost":
            return {
                "steps": ["Ask suppliers about their latest price rises.", "Aim for a 5% lower buying cost."],
                "decision": "Lower the buying cost by 5%",
                "goal": "profit",
                "changes": {"cost": -5},
            }
        case "recover_volume" | "sku_merchandising_review":
            more = 10 if action_type == "recover_volume" else 15
            return {
                "steps": [
                    "Check that your best sellers were in stock and easy to find.",
                    "Offer two items together at a small saving to sell more per order.",
                ],
                "decision": f"Sell more items{' of ' + target if target else ''}",
                "goal": "sales",
                "changes": {"quantity": more},
                "assumes": f"The amount assumes you sell {more}% more items at the same price.",
            }
        case _:
            return {
                "steps": [
                    "Check stock, visitors to your store and what others charged at that time.",
                    "Add a newer sales file next month to see whether it continues.",
                ],
                "decision": "Find out what caused the change",
                "goal": "sales",
            }


def default_steps(name: str) -> Action:
    """For a problem whose advice is already given under another problem."""
    return {
        "steps": ["Start with the other problems in this list. Fixing them helps here too."],
        "decision": f"Work on {name}" if name else "Work on this problem",
        "goal": "profit",
    }
