"""Builds issue records and good-news notes in one consistent shape."""

from __future__ import annotations

from typing import Any

import numpy as np

from business_agent.detection.common import assign_severity_by_impact, safe_rate_pct
from config import (
    DEFAULT_CURRENCY,
)


class IssueBuilder:
    """Sequential issue ID generator and collector with conflict tags."""

    def __init__(
        self,
        *,
        total_net_revenue: float = 0.0,
        total_gross_profit: float | None = None,
        currency: str = DEFAULT_CURRENCY,
    ) -> None:
        self.total_net_revenue = float(total_net_revenue)
        self.total_gross_profit = total_gross_profit
        self.currency = currency
        self.issues: list[dict[str, Any]] = []
        self.issue_tags: list[set[str]] = []

    def add_impact_issue(
        self,
        *,
        issue_name: str,
        business_area: str,
        affected_entity: str | None,
        current_value: float | int | None,
        previous_value: float | int | None,
        percentage_change: float | None,
        detection_rule: str,
        candidate_severity: str,
        explanation: str,
        money_impact: float | None,
        thresholds: dict[str, Any],
        entity_revenue_share_pct: float | None = None,
        conflict_tags: set[str] | None = None,
        severity_base: tuple[float, float | None] | None = None,
    ) -> None:
        final_sev, note = assign_severity_by_impact(
            candidate_severity,
            money_impact=money_impact,
            total_net_revenue=severity_base[0] if severity_base else self.total_net_revenue,
            total_gross_profit=severity_base[1] if severity_base else self.total_gross_profit,
            thresholds=thresholds,
            entity_revenue_share_pct=entity_revenue_share_pct,
        )
        full_explanation = f"{explanation} ({note})" if note else explanation
        impact_val = (
            round(abs(float(money_impact)), 2)
            if money_impact is not None and np.isfinite(money_impact)
            else None
        )
        impact_rev_pct = (
            safe_rate_pct(impact_val, self.total_net_revenue)
            if impact_val is not None and self.total_net_revenue > 0
            else None
        )
        profit_abs = (
            abs(float(self.total_gross_profit))
            if self.total_gross_profit is not None and float(self.total_gross_profit) != 0.0
            else None
        )
        impact_prof_pct = (
            safe_rate_pct(impact_val, profit_abs)
            if impact_val is not None and profit_abs is not None
            else None
        )
        issue_id = f"PERF-{len(self.issues) + 1:03d}"
        self.issues.append(
            {
                "issue_id": issue_id,
                "issue_name": issue_name,
                "business_area": business_area,
                "affected_entity": affected_entity,
                "current_value": current_value,
                "previous_value": previous_value,
                "percentage_change": percentage_change,
                "money_impact": impact_val,
                "money_impact_pct_of_revenue": impact_rev_pct,
                "money_impact_pct_of_profit": impact_prof_pct,
                "currency": self.currency,
                "detection_rule": detection_rule,
                "severity": final_sev,
                "explanation": full_explanation,
            }
        )
        self.issue_tags.append(set(conflict_tags or set()))


def add_good_news_candidate(
    candidates: list[dict[str, Any]],
    *,
    business_area: str,
    indicator: str,
    value: float | int | None,
    detail: str,
    conflict_tags: set[str],
) -> None:
    candidates.append(
        {
            "business_area": business_area,
            "indicator": indicator,
            "value": value,
            "detail": detail,
            "_conflict_tags": set(conflict_tags),
        }
    )


def filter_conflicting_good_news(
    candidates: list[dict[str, Any]],
    issue_tags_list: list[set[str]],
) -> list[dict[str, Any]]:
    """Drop any positive note that conflicts with a detected issue in the same scope."""
    active_tags: set[str] = set()
    for tags in issue_tags_list:
        active_tags.update(tags)

    cleaned: list[dict[str, Any]] = []
    for item in candidates:
        c_tags = item.get("_conflict_tags", set())
        if c_tags & active_tags:
            continue
        cleaned.append(
            {
                "business_area": item["business_area"],
                "indicator": item["indicator"],
                "value": item["value"],
                "detail": item["detail"],
            }
        )
    return cleaned
