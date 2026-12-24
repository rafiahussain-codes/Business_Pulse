"""BusinessPulse Analytics Business Analyst Agent package (Agent 2)."""

from business_agent.agent import run_business_agent
from business_agent.ai_explainer import (
    answer_business_question,
    build_decision_center_explanation,
    generate_business_explanation,
)
from business_agent.decision_tracker import (
    DEFAULT_DECISIONS_STORE,
    approve_and_save_decision,
    evaluate_all_decisions,
    evaluate_decision,
    get_decision,
    load_decisions,
)
from business_agent.kpi_calculator import (
    EXCLUDED_STATUSES,
    INCLUDED_FINANCIAL_STATUSES,
    SEPARATELY_TRACKED_STATUSES,
    calculate_category_kpis,
    calculate_kpis,
    calculate_line_metrics,
    calculate_monthly_kpis,
    calculate_overall_kpis,
    calculate_product_kpis,
    load_validated_inputs,
)
from business_agent.performance_detector import (
    DEFAULT_DETECTION_THRESHOLDS,
    DEFAULT_VISUALIZATIONS_DIR,
    detect_performance_issues,
    generate_performance_charts,
)
from business_agent.recommendation_engine import (
    generate_recommendations,
    verify_llm_text_grounded,
)
from business_agent.root_cause_investigator import (
    generate_investigation_charts,
    investigate_root_causes,
    investigate_single_issue,
)
from business_agent.what_if_simulator import (
    run_multiple_scenarios,
    simulate_scenario,
)

__all__ = [
    "run_business_agent",
    "EXCLUDED_STATUSES",
    "INCLUDED_FINANCIAL_STATUSES",
    "SEPARATELY_TRACKED_STATUSES",
    "calculate_category_kpis",
    "calculate_kpis",
    "calculate_line_metrics",
    "calculate_monthly_kpis",
    "calculate_overall_kpis",
    "calculate_product_kpis",
    "load_validated_inputs",
    "DEFAULT_DETECTION_THRESHOLDS",
    "DEFAULT_VISUALIZATIONS_DIR",
    "detect_performance_issues",
    "generate_performance_charts",
    "generate_investigation_charts",
    "investigate_root_causes",
    "investigate_single_issue",
    "run_multiple_scenarios",
    "simulate_scenario",
    "generate_recommendations",
    "verify_llm_text_grounded",
    "DEFAULT_DECISIONS_STORE",
    "approve_and_save_decision",
    "evaluate_all_decisions",
    "evaluate_decision",
    "get_decision",
    "load_decisions",
    "answer_business_question",
    "build_decision_center_explanation",
    "generate_business_explanation",
]
