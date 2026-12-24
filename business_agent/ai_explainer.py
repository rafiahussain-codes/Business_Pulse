"""Module 07: AI Explanation Module for BusinessPulse Analytics (Agent 2).

Translates verified outputs from Modules 01–06 into clear, simple English
answers for the four Business Decision Center questions:
  1. What happened?
  2. Why might it have happened?
  3. What should I do?
  4. Did it work?

Also answers targeted business questions strictly from calculated evidence.
Never invents KPI values, causes, or unsupported findings; when evidence is
insufficient, explicitly says so. Supports optional guarded LLM narration with
deterministic fallback.
"""

from __future__ import annotations

import json
import logging
from typing import Any, Callable

from business_agent.recommendation_engine import (
    _call_gemini_text,
    verify_llm_text_grounded,
)
from integrations.gemini_service import generate_gemini_response

logger = logging.getLogger(__name__)


def _narrate_with_optional_llm(
    deterministic_text: str,
    evidence_pack: dict[str, Any],
    instruction: str,
    *,
    use_llm: bool = False,
    llm_client: Callable[[str], str] | None = None,
) -> tuple[str, str]:
    """Optionally polish deterministic text with an LLM, strictly verified by numeric guardrails."""
    if not use_llm:
        return deterministic_text, "deterministic"

    prompt = (
        f"{instruction}\n"
        "Use ONLY facts and exact numbers from the JSON evidence below. "
        "Never invent numbers, causes, or guarantees. If evidence is insufficient, say so clearly.\n"
        f"{json.dumps(evidence_pack, indent=2)}"
    )
    llm_output = llm_client(prompt) if llm_client is not None else _call_gemini_text(prompt)
    if llm_output and verify_llm_text_grounded(llm_output, evidence_pack):
        return llm_output.strip(), "llm_verified"
    return deterministic_text, "deterministic_fallback"


def _build_what_happened(
    kpi_result: dict[str, Any],
    detection_report: dict[str, Any],
) -> tuple[str, dict[str, Any]]:
    overall = kpi_result.get("overall_kpis", {})
    period = kpi_result.get("metadata", {}).get("reporting_period", {})
    summary = detection_report.get("overall_performance_summary", {})
    top_prods = kpi_result.get("product_kpis", {}).get("best_performing_products", [])
    top_issues = [
        i for i in detection_report.get("issues", []) if i.get("severity") in ("Critical", "Warning")
    ][:3]

    gross_profit_val = overall.get("gross_profit")
    profit_str = f"{gross_profit_val:,.2f}" if gross_profit_val is not None else "Not available"
    margin_val = overall.get("profit_margin_pct")
    margin_str = f"{margin_val}%" if margin_val is not None else "Not available"

    parts = [
        f"From {period.get('start_date')} to {period.get('end_date')}, you made "
        f"{overall.get('net_revenue', 0.0):,.2f} in revenue and {profit_str} in gross profit "
        f"(profit margin: {margin_str}) from {overall.get('total_orders', 0)} orders."
    ]
    if top_prods:
        leader = top_prods[0]
        parts.append(f"Your best seller was {leader['product_name']}, with {leader['net_revenue']:,.2f} in revenue.")
    if top_issues:
        parts.append(f"The main problem: {top_issues[0]['issue_name'].lower()}. {top_issues[0].get('explanation', '')}")
    else:
        parts.append("No significant problems were found.")

    evidence = {
        "reporting_period": period,
        "overall_kpis": overall,
        "health_status": summary.get("health_status"),
        "top_issues": top_issues,
    }
    return " ".join(parts), evidence


def _build_why_it_happened(
    investigation_report: dict[str, Any],
) -> tuple[str, dict[str, Any]]:
    invs = investigation_report.get("investigations", [])
    if not invs:
        text = "No performance problems required root-cause investigation in this period."
        return text, {"investigations": []}

    reasons: list[str] = []
    # Explain the main problem only; reasons for different problems do not mix.
    for inv in invs[:1]:
        for factor in inv.get("possible_contributing_factors", []):
            if not factor.startswith("Insufficient data") and factor not in reasons:
                reasons.append(factor)
    if reasons:
        text = " ".join(reasons[:4]) + " These are patterns in your sales data; they do not prove the cause on their own."
    else:
        text = "Insufficient data to determine why. The sales file does not show a clear reason."
    return text, {"investigations": invs[:4]}


def _build_what_should_i_do(
    recommendation_report: dict[str, Any],
) -> tuple[str, dict[str, Any]]:
    recs = recommendation_report.get("recommendations", [])
    if not recs:
        text = "No corrective actions are currently recommended because no material issues were flagged."
        return text, {"recommendations": []}

    lines: list[str] = []
    for rec in recs[:3]:
        impact = rec.get("estimated_profit_impact")
        impact_note = (
            f" (could be worth up to {impact:,.2f} in profit per month; an estimate, not a guarantee)"
            if impact is not None and impact > 0
            else ""
        )
        lines.append(f"{rec['priority_rank']}. {rec['title']}{impact_note}.")
    return " ".join(lines), {"recommendations": recs[:3]}


def _build_did_it_work(
    decision_evaluation_report: dict[str, Any] | None,
) -> tuple[str, dict[str, Any]]:
    if not decision_evaluation_report or decision_evaluation_report.get("total_decisions", 0) == 0:
        text = (
            "Insufficient decision history: no prior approved decisions are available to evaluate yet. "
            "Save a decision in 'What to do next' to track future outcomes."
        )
        return text, {"evaluations": []}

    evals = decision_evaluation_report.get("evaluations", [])
    summaries = [e.get("summary", "") for e in evals[:4] if e.get("summary")]
    text = f"{decision_evaluation_report.get('summary', '')} " + " ".join(summaries)
    return text.strip(), {"evaluations": evals[:4]}


def build_decision_center_explanation(
    *,
    kpi_result: dict[str, Any],
    detection_report: dict[str, Any],
    investigation_report: dict[str, Any],
    recommendation_report: dict[str, Any],
    decision_evaluation_report: dict[str, Any] | None = None,
    use_llm: bool = False,
    llm_client: Callable[[str], str] | None = None,
) -> dict[str, Any]:
    """Generate the 4-question Business Decision Center explanation in plain English."""
    errors: list[str] = []
    if not isinstance(kpi_result, dict) or kpi_result.get("status") != "success":
        errors.append("Valid Module 01 kpi_result is required.")
    if not isinstance(detection_report, dict) or detection_report.get("status") != "success":
        errors.append("Valid Module 02 detection_report is required.")
    if not isinstance(investigation_report, dict) or investigation_report.get("status") != "success":
        errors.append("Valid Module 03 investigation_report is required.")
    if not isinstance(recommendation_report, dict) or recommendation_report.get("status") != "success":
        errors.append("Valid Module 05 recommendation_report is required.")

    if errors:
        return {"status": "error", "errors": errors, "decision_center": {}}

    q1_raw, q1_ev = _build_what_happened(kpi_result, detection_report)
    q2_raw, q2_ev = _build_why_it_happened(investigation_report)
    q3_raw, q3_ev = _build_what_should_i_do(recommendation_report)
    q4_raw, q4_ev = _build_did_it_work(decision_evaluation_report)

    q1_text, q1_src = _narrate_with_optional_llm(
        q1_raw, q1_ev, "Explain 'What happened?' in simple English.", use_llm=use_llm, llm_client=llm_client
    )
    q2_text, q2_src = _narrate_with_optional_llm(
        q2_raw, q2_ev, "Explain 'Why might it have happened?' in simple English.", use_llm=use_llm, llm_client=llm_client
    )
    q3_text, q3_src = _narrate_with_optional_llm(
        q3_raw, q3_ev, "Explain 'What should I do?' in simple English.", use_llm=use_llm, llm_client=llm_client
    )
    q4_text, q4_src = _narrate_with_optional_llm(
        q4_raw, q4_ev, "Explain 'Did it work?' in simple English.", use_llm=use_llm, llm_client=llm_client
    )

    return {
        "status": "success",
        "errors": [],
        "decision_center": {
            "what_happened": {"answer": q1_text, "source": q1_src},
            "why_might_it_have_happened": {"answer": q2_text, "source": q2_src},
            "what_should_i_do": {"answer": q3_text, "source": q3_src},
            "did_it_work": {"answer": q4_text, "source": q4_src},
        },
        "executive_summary": f"{q1_text} {q3_text}",
    }


def answer_business_question(
    question: str,
    *,
    kpi_result: dict[str, Any],
    detection_report: dict[str, Any] | None = None,
    investigation_report: dict[str, Any] | None = None,
    recommendation_report: dict[str, Any] | None = None,
    decision_evaluation_report: dict[str, Any] | None = None,
    use_llm: bool = False,
    llm_client: Callable[[str], str] | None = None,
) -> dict[str, Any]:
    """Answer a user's business question strictly from calculated module outputs.

    Explicitly reports insufficient evidence when the question asks for data
    not present in the dataset or module outputs.
    """
    if not str(question).strip():
        return {
            "status": "error",
            "errors": ["Question cannot be empty."],
            "answer": "",
            "grounded": False,
        }
    if not isinstance(kpi_result, dict) or kpi_result.get("status") != "success":
        return {
            "status": "error",
            "errors": ["Valid Module 01 kpi_result is required to answer questions."],
            "answer": "",
            "grounded": False,
        }

    q = question.lower().strip()
    overall = kpi_result.get("overall_kpis", {})

    # 1. Decision tracking ("did it work", "decision")
    if any(k in q for k in ("did it work", "decision", "target", "track")):
        raw, ev = _build_did_it_work(decision_evaluation_report)
        text, src = _narrate_with_optional_llm(raw, ev, f"Answer: {question}", use_llm=use_llm, llm_client=llm_client)
        return {"status": "success", "question": question, "answer": text, "evidence_used": ev, "source": src, "grounded": True}

    # 2. Recommendations ("what should i do", "recommend", "improve", "action")
    if any(k in q for k in ("what should i do", "recommend", "action", "improve")):
        if not recommendation_report or recommendation_report.get("status") != "success":
            return {
                "status": "success",
                "question": question,
                "answer": "Insufficient evidence: recommendation outputs are not available yet.",
                "evidence_used": {},
                "source": "deterministic",
                "grounded": True,
            }
        raw, ev = _build_what_should_i_do(recommendation_report)
        text, src = _narrate_with_optional_llm(raw, ev, f"Answer: {question}", use_llm=use_llm, llm_client=llm_client)
        return {"status": "success", "question": question, "answer": text, "evidence_used": ev, "source": src, "grounded": True}

    # 3. Root cause ("why", "cause", "reason")
    if any(k in q for k in ("why", "cause", "reason")):
        if not investigation_report or investigation_report.get("status") != "success":
            return {
                "status": "success",
                "question": question,
                "answer": "Insufficient evidence: root-cause investigation outputs are not available.",
                "evidence_used": {},
                "source": "deterministic",
                "grounded": True,
            }
        raw, ev = _build_why_it_happened(investigation_report)
        text, src = _narrate_with_optional_llm(raw, ev, f"Answer: {question}", use_llm=use_llm, llm_client=llm_client)
        return {"status": "success", "question": question, "answer": text, "evidence_used": ev, "source": src, "grounded": True}

    # 4. Best / worst products
    if any(k in q for k in ("best", "worst", "top product", "lowest product", "product")):
        best = kpi_result.get("product_kpis", {}).get("best_performing_products", [])
        worst = kpi_result.get("product_kpis", {}).get("lowest_performing_products", [])
        if not best:
            return {
                "status": "success",
                "question": question,
                "answer": "Insufficient evidence: no product-level KPIs are available.",
                "evidence_used": {},
                "source": "deterministic",
                "grounded": True,
            }
        b = best[0]
        w = worst[0] if worst else best[-1]
        b_prof = f"{b['gross_profit']:,.2f}" if b.get("gross_profit") is not None else "Not available"
        b_marg = f"{b['profit_margin_pct']}%" if b.get("profit_margin_pct") is not None else "Not available"
        w_prof = f"{w['gross_profit']:,.2f}" if w.get("gross_profit") is not None else "Not available"
        w_marg = f"{w['profit_margin_pct']}%" if w.get("profit_margin_pct") is not None else "Not available"
        raw = (
            f"Best-performing product: {b['product_name']} ({b['product_id']}) with "
            f"{b['net_revenue']:,.2f} net revenue and {b_prof} gross profit ({b_marg} margin). "
            f"Lowest-performing product: {w['product_name']} ({w['product_id']}) with "
            f"{w['net_revenue']:,.2f} net revenue and {w_prof} gross profit ({w_marg} margin)."
        )
        ev = {"best_product": b, "lowest_product": w}
        text, src = _narrate_with_optional_llm(raw, ev, f"Answer: {question}", use_llm=use_llm, llm_client=llm_client)
        return {"status": "success", "question": question, "answer": text, "evidence_used": ev, "source": src, "grounded": True}

    # 5. Category performance
    if "category" in q or "categories" in q:
        cats = kpi_result.get("category_kpis", [])
        if not cats:
            return {
                "status": "success",
                "question": question,
                "answer": "Insufficient evidence: no category KPIs are available.",
                "evidence_used": {},
                "source": "deterministic",
                "grounded": True,
            }
        top_c = cats[0]
        c_prof = f"{top_c['gross_profit']:,.2f}" if top_c.get("gross_profit") is not None else "Not available"
        c_marg = f"{top_c['profit_margin_pct']}%" if top_c.get("profit_margin_pct") is not None else "Not available"
        raw = (
            f"Leading category is '{top_c['category']}' with {top_c['net_revenue']:,.2f} net revenue, "
            f"{c_prof} gross profit, and {c_marg} profit margin."
        )
        ev = {"categories": cats}
        text, src = _narrate_with_optional_llm(raw, ev, f"Answer: {question}", use_llm=use_llm, llm_client=llm_client)
        return {"status": "success", "question": question, "answer": text, "evidence_used": ev, "source": src, "grounded": True}

    # 6. Revenue / profit / margin / orders / what happened
    if any(k in q for k in ("revenue", "profit", "margin", "order", "sales", "aov", "what happened", "summary", "problem", "issue")):
        if detection_report and detection_report.get("status") == "success":
            raw, ev = _build_what_happened(kpi_result, detection_report)
        else:
            gp_val = overall.get("gross_profit")
            pm_val = overall.get("profit_margin_pct")
            gp_str = f"{gp_val:,.2f}" if gp_val is not None else "Not available"
            pm_str = f"{pm_val}%" if pm_val is not None else "Not available"
            raw = (
                f"Net revenue is {overall.get('net_revenue', 0.0):,.2f}, gross profit is "
                f"{gp_str}, profit margin is {pm_str}, "
                f"across {overall.get('total_orders', 0)} unique orders."
            )
            ev = {"overall_kpis": overall}
        text, src = _narrate_with_optional_llm(raw, ev, f"Answer: {question}", use_llm=use_llm, llm_client=llm_client)
        return {"status": "success", "question": question, "answer": text, "evidence_used": ev, "source": src, "grounded": True}

    # 7. Anything outside available transactional data -> explicitly refuse to invent
    return {
        "status": "success",
        "question": question,
        "answer": (
            "Insufficient evidence in the available dataset and analytics outputs to answer this question. "
            "I can only answer questions supported by validated sales KPIs, detected issues, root-cause "
            "investigations, recommendations, and tracked decisions."
        ),
        "evidence_used": {},
        "source": "deterministic",
        "grounded": True,
    }


def generate_business_explanation(
    *,
    kpi_result: dict[str, Any],
    detection_report: dict[str, Any],
    investigation_report: dict[str, Any],
    recommendation_report: dict[str, Any],
    decision_evaluation_report: dict[str, Any] | None = None,
    use_llm: bool = True,
    model: str | None = None,
    timeout_seconds: float = 30.0,
    llm_caller: Callable[[str], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Generate a unified simple-English business explanation from Agent 2 outputs.

    Passes KPI results, detected performance issues, root causes, and
    recommendations to Gemini (when use_llm=True), enforces strict numeric
    grounding so Gemini cannot invent metrics, and falls back safely to the
    deterministic explanation on API errors or empty responses.
    """
    dc_result = build_decision_center_explanation(
        kpi_result=kpi_result,
        detection_report=detection_report,
        investigation_report=investigation_report,
        recommendation_report=recommendation_report,
        decision_evaluation_report=decision_evaluation_report,
        use_llm=False,
    )
    if dc_result.get("status") != "success":
        return {
            "status": "error",
            "errors": dc_result.get("errors", ["Invalid Agent 2 inputs."]),
            "explanation": "",
            "source": "error",
            "gemini_status": "not_called",
            "error_detail": None,
            "evidence_used": {},
        }

    dc = dc_result["decision_center"]
    deterministic_summary = (
        f"**What happened.** {dc['what_happened']['answer']}\n"
        f"**Why.** {dc['why_might_it_have_happened']['answer']}\n"
        f"**What to do.** {dc['what_should_i_do']['answer']}\n"
        f"**Did it work?** {dc['did_it_work']['answer']}"
    )

    evidence_pack = {
        "reporting_period": kpi_result.get("metadata", {}).get("reporting_period", {}),
        "overall_kpis": kpi_result.get("overall_kpis", {}),
        "status_breakdown": kpi_result.get("status_breakdown", []),
        "channel_kpis": kpi_result.get("channel_kpis", []),
        "top_products": kpi_result.get("product_kpis", {}).get("best_performing_products", [])[:3],
        "lowest_products": kpi_result.get("product_kpis", {}).get("lowest_performing_products", [])[:3],
        "category_kpis": kpi_result.get("category_kpis", []),
        "detected_issues": [
            {
                "issue_id": i.get("issue_id"),
                "issue_name": i.get("issue_name"),
                "affected_entity": i.get("affected_entity"),
                "severity": i.get("severity"),
                "current_value": i.get("current_value"),
                "previous_value": i.get("previous_value"),
                "percentage_change": i.get("percentage_change"),
                "explanation": i.get("explanation"),
            }
            for i in detection_report.get("issues", [])
            if i.get("severity") in ("Critical", "Warning")
        ][:5],
        "root_causes": [
            {
                "issue_id": inv.get("issue_id"),
                "problem": inv.get("original_detected_problem"),
                "confidence_level": inv.get("confidence_level"),
                "possible_contributing_factors": inv.get("possible_contributing_factors", [])[:2],
            }
            for inv in investigation_report.get("investigations", [])[:5]
        ],
        "recent_performance": detection_report.get("recent_performance"),
        "recommendations": [
            {
                "recommendation_id": r.get("recommendation_id"),
                "priority_tier": r.get("priority_tier"),
                "title": r.get("title"),
                "estimated_profit_impact": r.get("estimated_profit_impact"),
                "estimated_revenue_impact": r.get("estimated_revenue_impact"),
            }
            for r in recommendation_report.get("recommendations", [])[:5]
        ],
        "decision_tracking": (
            decision_evaluation_report.get("summary")
            if decision_evaluation_report
            else "No prior decisions evaluated."
        ),
    }

    if not use_llm:
        return {
            "status": "success",
            "errors": [],
            "explanation": deterministic_summary,
            "source": "deterministic",
            "gemini_status": "skipped",
            "error_detail": None,
            "evidence_used": evidence_pack,
        }

    prompt = (
        "You are a business analyst explaining verified analytics results to a business owner in simple English.\n"
        "Strict rules:\n"
        "1. Use ONLY the facts and exact numbers present in the JSON evidence below.\n"
        "2. Do NOT invent, estimate, re-round, or abbreviate any numbers (e.g., do not convert numbers to millions).\n"
        "3. Do NOT claim correlation proves causation or guarantee future outcomes.\n"
        "4. Cover these four short sections clearly: What happened, Why might it have happened, What should I do, Did it work.\n\n"
        f"EVIDENCE JSON:\n{json.dumps(evidence_pack, indent=2)}"
    )

    gemini_res = (
        llm_caller(prompt)
        if llm_caller is not None
        else generate_gemini_response(prompt, model=model, timeout_seconds=timeout_seconds)
    )

    if gemini_res.get("status") == "success" and gemini_res.get("text"):
        text = gemini_res["text"].strip()
        if verify_llm_text_grounded(text, evidence_pack):
            return {
                "status": "success",
                "errors": [],
                "explanation": text,
                "source": "gemini_verified",
                "gemini_status": "success",
                "model": gemini_res.get("model"),
                "error_detail": None,
                "evidence_used": evidence_pack,
            }
        logger.warning("Gemini output failed numeric grounding check; using deterministic fallback.")
        return {
            "status": "success",
            "errors": [],
            "explanation": deterministic_summary,
            "source": "deterministic_fallback",
            "gemini_status": "rejected_ungrounded",
            "model": gemini_res.get("model"),
            "error_detail": "Gemini output contained numbers not present in calculated evidence.",
            "evidence_used": evidence_pack,
        }

    err_detail = f"{gemini_res.get('error_type')}: {gemini_res.get('message')}"
    logger.warning("Gemini API unavailable (%s); using deterministic fallback.", err_detail)
    return {
        "status": "success",
        "errors": [],
        "explanation": deterministic_summary,
        "source": "deterministic_fallback",
        "gemini_status": "error",
        "model": gemini_res.get("model"),
        "error_detail": err_detail,
        "evidence_used": evidence_pack,
    }
