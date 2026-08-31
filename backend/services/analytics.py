"""Small computed datasets for the Update 1.1 command center."""
from __future__ import annotations

from collections import Counter
from decimal import Decimal

from services.store import (
    CASES, CASE_LIFECYCLES, CONTRACT_FINDINGS, DOCUMENT_FINDINGS, EVIDENCE_FINDINGS,
    PAYMENT_FINDINGS, RECOVERY_RECOMMENDATIONS, VERIFICATION_FINDINGS,
)


def _number(value: Decimal | int | float | None) -> float:
    return float(value or 0)


def _days_overdue(case_id: str) -> int:
    recommendation = RECOVERY_RECOMMENDATIONS.get(case_id)
    if not recommendation:
        return 0
    factor = next((item for item in recommendation.considered_factors if item.startswith("days_overdue=")), None)
    return int(factor.split("=", 1)[1]) if factor else 0


def _issues(case_id: str) -> list[str]:
    values: list[str] = []
    documents = [item for item in DOCUMENT_FINDINGS.values() if item.case_id == case_id]
    payment = PAYMENT_FINDINGS.get(case_id)
    evidence = EVIDENCE_FINDINGS.get(case_id)
    verification = VERIFICATION_FINDINGS.get(case_id)
    for document in documents:
        if document.extraction_status == "ocr_unavailable":
            values.append("Document could not be read because OCR is unavailable.")
        elif document.extraction_status == "ocr_required":
            values.append("OCR is required before this document can be investigated.")
        elif document.extraction_status == "partial":
            values.append("Document extraction is partial and needs review.")
        elif document.extraction_status == "failed":
            values.append("Document extraction failed and needs review.")
    if payment:
        values.extend(payment.unresolved_issues)
        if payment.financial_summary.unapplied_payments:
            values.append("Unapplied payment")
        if payment.financial_summary.failed_payments:
            values.append("Failed payment")
        if payment.financial_summary.duplicate_payments:
            values.append("Duplicate payment")
    if evidence:
        values.extend(
            f"{claim.status.value}: {claim.claim}"
            for claim in evidence.findings
            if claim.status.value in {"contradicted", "conflicting", "ambiguous", "missing_evidence"}
        )
    if verification:
        values.extend(verification.unresolved_conflicts)
        values.extend(verification.missing_evidence)
    return list(dict.fromkeys(values))


def _human_attention_reason(issues: list[str], outstanding: float | None, days_overdue: int) -> str:
    """Convert internal issue strings to plain business English."""
    if not issues:
        if outstanding is not None and outstanding > 0:
            return f"Payment of {_format_inr(outstanding)} is overdue and needs a follow-up"
        return "Investigation required before next action"
    raw = issues[0]
    lowered = raw.casefold()
    # Strip internal prefixes like "conflicting:", "missing_evidence:", etc.
    for prefix in ("conflicting:", "missing_evidence:", "contradicted:", "ambiguous:", "conflicting: ", "missing_evidence: "):
        if raw.lower().startswith(prefix):
            raw = raw[len(prefix):].strip()
            break
    # Categorise and rephrase
    if "unapplied payment" in lowered or "payment" in lowered and "unmatched" in lowered:
        return "A payment could not be matched to this invoice"
    if "failed payment" in lowered:
        return "A failed payment needs review"
    if "duplicate payment" in lowered:
        return "A possible duplicate payment was detected"
    if "ocr is unavailable" in lowered:
        return "Document could not be read because OCR is unavailable."
    if "ocr is required" in lowered:
        return "OCR is required before this document can be investigated."
    if "extraction is partial" in lowered:
        return "Document extraction is partial and needs review."
    if "extraction failed" in lowered:
        return "Document extraction failed and needs review."
    if "deduction" in lowered and ("unsupported" in lowered or "missing" in lowered):
        return "Buyer deduction is not supported by the available evidence"
    if "contract" in lowered and "missing" in lowered:
        return "The contract required to verify this deduction is missing"
    if "credit note" in lowered:
        return "An unapproved credit note needs verification"
    if "delivery" in lowered and ("contradict" in lowered or "dispute" in lowered):
        return "Delivery evidence contradicts the buyer's claim"
    if "payment" in lowered and "invoice" in lowered:
        return "Payment records do not match this invoice"
    if "missing" in lowered:
        return "Supporting document is missing"
    if "conflict" in lowered or "contradict" in lowered:
        return "Conflicting information needs verification"
    # Fallback: return cleaned raw string, capitalised
    cleaned = raw.strip().rstrip(".")
    if cleaned:
        return cleaned[0].upper() + cleaned[1:]
    return "Case needs attention"


def _format_inr(amount: float) -> str:
    """Format a number as short Indian Rupee string."""
    if amount >= 10_00_000:
        return f"\u20b9{amount / 10_00_000:.1f}L".replace(".0L", "L")
    if amount >= 1_000:
        return f"\u20b9{amount / 1_000:.0f}K"
    return f"\u20b9{amount:.0f}"


def attention_cases() -> list[dict]:
    results = []
    for case_id, case in CASES.items():
        verification = VERIFICATION_FINDINGS.get(case_id)
        recommendation = RECOVERY_RECOMMENDATIONS.get(case_id)
        evidence = EVIDENCE_FINDINGS.get(case_id)
        issues = _issues(case_id)
        outstanding = (
            _number(verification.financial_state.verified_outstanding)
            if verification and verification.financial_state else None
        )
        outstanding_value = outstanding or 0
        needs_attention = bool(
            verification is None or issues or outstanding_value > 0 or (
                verification and verification.status.value not in {"verified", "conflict_resolved"}
            ) or (recommendation and recommendation.primary_action.value == "human_review")
        )
        if not needs_attention:
            continue
        evidence_health = 100
        if evidence and evidence.statistics.total_claims:
            good = evidence.statistics.supported_claims
            evidence_health = round(good / evidence.statistics.total_claims * 100)
        days_overdue = _days_overdue(case_id)
        issue_count = len(issues)
        risk = (
            "critical" if outstanding_value > 10_00_000 and issue_count >= 3 else
            "high" if issue_count >= 3 or (verification and verification.human_review_required) else
            "medium"
        )

        # What-to-do label from recommendation action
        action_map = {
            "request_missing_document": "Review missing document",
            "reconcile_payment": "Check unmatched payment",
            "correct_invoice": "Correct the invoice",
            "friendly_reminder": "Send payment reminder",
            "payment_followup": "Follow up for payment",
            "negotiate": "Negotiate resolution",
            "dispute_resolution": "Review buyer dispute",
            "request_payment_confirmation": "Confirm payment with buyer",
            "final_demand_preparation": "Review formal demand draft",
            "escalation_preparation": "Review escalation draft",
            "human_review": "Review recommendation",
        }
        rec_action = recommendation.primary_action.value if recommendation else None
        lifecycle = CASE_LIFECYCLES.get(case_id).value if case_id in CASE_LIFECYCLES else "new"
        document_statuses = {item.extraction_status for item in DOCUMENT_FINDINGS.values() if item.case_id == case_id}
        analysis_status = (
            "ocr_unavailable" if "ocr_unavailable" in document_statuses else
            "ocr_required" if "ocr_required" in document_statuses else
            "partial" if "partial" in document_statuses else
            "failed" if "failed" in document_statuses else
            "completed" if document_statuses else "not_run"
        )
        what_to_do = action_map.get(rec_action, "Review case") if rec_action else "Investigate case"
        if analysis_status == "ocr_unavailable":
            what_to_do = "Install OCR or provide a readable invoice"

        results.append({
            "case_id": case_id,
            "customer": case.customer,
            "lifecycle": lifecycle,
            "analysis_status": analysis_status,
            "outstanding": outstanding,
            "days_overdue": days_overdue,
            "risk": risk,
            "attention_reason": _human_attention_reason(issues, outstanding, days_overdue),
            "issue_count": issue_count,
            "evidence_health": evidence_health,
            "verification_status": verification.status.value if verification else "not_run",
            "recommended_action": rec_action,
            "what_to_do": what_to_do,
        })
    return sorted(results, key=lambda item: (
        item["risk"] not in {"critical", "high"},
        item["risk"] != "critical",
        -(item["outstanding"] or 0),
    ))


def dashboard_summary() -> dict:
    attention = attention_cases()
    verified_states = [
        item.financial_state for item in VERIFICATION_FINDINGS.values() if item.financial_state
    ]
    return {
        "total_cases": len(CASES),
        "attention_cases": len(attention),
        "healthy_cases": max(0, len(CASES) - len(attention)),
        "total_invoice": sum(_number(item.invoice_principal) for item in verified_states),
        "total_paid": sum(_number(item.verified_payments) for item in verified_states),
        "total_credits": sum(_number(item.approved_credits) for item in verified_states),
        "total_outstanding": sum(_number(item.verified_outstanding) for item in verified_states),
        "unresolved_conflicts": sum(len(item.unresolved_conflicts) for item in VERIFICATION_FINDINGS.values()),
        "missing_evidence": sum(len(item.missing_evidence) for item in VERIFICATION_FINDINGS.values()),
        "pending_approval": sum(case.human_approval is None for case in CASES.values() if case.case_id in RECOVERY_RECOMMENDATIONS),
    }


def aging_buckets() -> list[dict]:
    buckets = [("Current", 0, 0), ("1-30", 1, 30), ("31-60", 31, 60), ("61-90", 61, 90), ("90+", 91, 10**9)]
    output = []
    for label, lower, upper in buckets:
        ids = [case_id for case_id in CASES if lower <= _days_overdue(case_id) <= upper]
        amount = sum(
            _number(VERIFICATION_FINDINGS[case_id].financial_state.verified_outstanding)
            for case_id in ids
            if case_id in VERIFICATION_FINDINGS and VERIFICATION_FINDINGS[case_id].financial_state
        )
        output.append({"bucket": label, "case_count": len(ids), "amount": amount})
    return output


def issue_distribution() -> list[dict]:
    counter = Counter()
    for case_id in CASES:
        for issue in _issues(case_id):
            lowered = issue.casefold()
            category = (
                "Missing documents" if "missing" in lowered else
                "Payment problems" if "payment" in lowered or "unapplied" in lowered else
                "Evidence conflicts" if "contradict" in lowered or "conflict" in lowered else
                "Contract issues" if "contract" in lowered or "ambiguous" in lowered else
                "Other review"
            )
            counter[category] += 1
    return [{"label": key, "count": value} for key, value in counter.most_common()]


def evidence_health() -> dict:
    totals = Counter()
    sources = Counter()
    for finding in EVIDENCE_FINDINGS.values():
        for claim in finding.findings:
            totals[claim.status.value] += 1
        sources.update(finding.statistics.source_distribution)
    return {
        "claims": dict(totals),
        "sources": dict(sources),
        "total_claims": sum(totals.values()),
        "missing_evidence": totals["missing_evidence"],
        "conflicts": totals["conflicting"] + totals["contradicted"],
    }


def payment_health() -> dict:
    decisions = Counter()
    reconciled = unresolved = 0.0
    for finding in PAYMENT_FINDINGS.values():
        decisions.update(item.decision.value for item in finding.payments)
        reconciled += _number(finding.financial_summary.verified_payments)
        unresolved += _number(finding.financial_summary.unapplied_payments)
    return {"decisions": dict(decisions), "reconciled_amount": reconciled, "unresolved_amount": unresolved}


def agent_stats(agent: str) -> dict:
    if agent == "document":
        types = Counter(item.document_type.value for item in DOCUMENT_FINDINGS.values())
        return {"processed": len(DOCUMENT_FINDINGS), "distribution": dict(types), "low_confidence": sum(item.classification_confidence < .7 for item in DOCUMENT_FINDINGS.values()), "failures": sum(item.extraction_status not in {"completed", "partial"} for item in DOCUMENT_FINDINGS.values()), "partial": sum(item.extraction_status == "partial" for item in DOCUMENT_FINDINGS.values())}
    if agent == "payment":
        return payment_health()
    if agent == "contract":
        statuses = Counter(rule.status.value for finding in CONTRACT_FINDINGS.values() for rule in finding.rules)
        return {"contracts": len(CONTRACT_FINDINGS), "rules": sum(statuses.values()), "statuses": dict(statuses)}
    if agent == "evidence":
        return evidence_health()
    if agent == "verification":
        statuses = Counter(item.status.value for item in VERIFICATION_FINDINGS.values())
        return {"cases": len(VERIFICATION_FINDINGS), "statuses": dict(statuses), "human_review": sum(item.human_review_required for item in VERIFICATION_FINDINGS.values())}
    if agent == "recovery":
        actions = Counter(item.primary_action.value for item in RECOVERY_RECOMMENDATIONS.values())
        return {"recommendations": len(RECOVERY_RECOMMENDATIONS), "actions": dict(actions), "pending_approval": sum(CASES[key].human_approval is None for key in RECOVERY_RECOMMENDATIONS)}
    if agent == "supervisor":
        return {"investigated": len(RECOVERY_RECOMMENDATIONS), "attention": len(attention_cases()), "events": sum(len(case.timeline) for case in CASES.values())}
    raise ValueError("Unknown agent")
