"""Private, post-output benchmark for the Payment Reconciliation Agent.

The production loader and agent receive raw case documents only. Answer keys and
curated expected decisions are opened only after each finding is complete.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from decimal import Decimal
from pathlib import Path

from agents.payment_reconciliation import PaymentReconciliationAgent
from payment_processing.loader import load_payment_case
from schemas.payment_reconciliation import CreditDecision, PaymentDecision, PaymentFinding
from services.demo import active_case_directories


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATASET_ROOT = PROJECT_ROOT / "demo_data" / "source" / "RecoverOS_Dataset" / "cases"
HOLDOUT_CASE_IDS = ("REC-2007", "REC-2009")
DEV_CASE_IDS = tuple(
    case_id
    for case_id in (path.name for path in active_case_directories(DATASET_ROOT))
    if case_id not in HOLDOUT_CASE_IDS and any(
        (DATASET_ROOT / case_id / name).is_file()
        for name in ("invoice.json", "invoice.pdf.txt", "invoice.pdf")
    )
)

# Evaluator-only labels. They are deliberately outside production modules.
EXPECTED_PAYMENT_DECISIONS = {
    "REC-2003": {"TX-3001": PaymentDecision.VERIFIED},
    "REC-2004": {"TX-4001": PaymentDecision.VERIFIED},
    "REC-2005": {
        "TX001": PaymentDecision.UNMATCHED,
        "TX002": PaymentDecision.VERIFIED,
        "TX003": PaymentDecision.FAILED,
        "TX004": PaymentDecision.VERIFIED,
    },
    "REC-2006": {"TX-6001": PaymentDecision.VERIFIED},
    "REC-2007": {"TX-7001": PaymentDecision.VERIFIED},
    "REC-2008": {
        "TX-8001": PaymentDecision.VERIFIED,
        "TX-8002": PaymentDecision.AMBIGUOUS,
    },
    "REC-2010": {"TX-10001": PaymentDecision.VERIFIED},
}
EXPECTED_CREDIT_DECISIONS = {
    "REC-2006": {"CN-001": CreditDecision.PENDING, "CN-002": CreditDecision.APPLIED},
    "REC-2010": {"CN-101": CreditDecision.UNVERIFIED},
}


@dataclass(frozen=True)
class PaymentCaseEvaluation:
    case_id: str
    split: str
    confirmed_paid_match: bool
    approved_credit_match: bool | None
    arithmetic_match: bool
    decision_checks: int
    decision_matches: int
    citation_total: int
    citation_valid: int


@dataclass(frozen=True)
class PaymentBenchmarkReport:
    agent: str
    dev_case_ids: tuple[str, ...]
    holdout_case_ids: tuple[str, ...]
    cases: tuple[PaymentCaseEvaluation, ...]
    confirmed_paid_accuracy: float
    approved_credit_accuracy: float
    arithmetic_accuracy: float
    decision_accuracy: float
    citation_accuracy: float
    unsupported_claim_rate: float


def _normalise(value: str) -> str:
    return " ".join(value.casefold().split())


def _expected_paid(ground_truth: dict) -> Decimal:
    value = ground_truth.get("confirmed_paid", ground_truth.get("actual_paid", 0))
    return Decimal(str(value))


def _expected_approved_credit(ground_truth: dict, has_credit_documents: bool) -> Decimal | None:
    outstanding = ground_truth.get("verified_outstanding")
    if not has_credit_documents or not isinstance(outstanding, (int, float)):
        return None
    return max(
        Decimal("0"),
        Decimal(str(ground_truth["invoice_amount"]))
        - _expected_paid(ground_truth)
        - Decimal(str(outstanding)),
    )


def _citation_score(finding: PaymentFinding, case_dir: Path) -> tuple[int, int]:
    valid = 0
    for citation in finding.evidence:
        source = next((path for path in case_dir.rglob("*") if path.is_file() and path.name == citation.document_name), None)
        if source is None:
            continue
        raw = source.read_text(encoding="utf-8", errors="replace")
        if _normalise(citation.extracted_text) in _normalise(raw):
            valid += 1
    return valid, len(finding.evidence)


def evaluate_case(case_id: str, agent: PaymentReconciliationAgent | None = None) -> PaymentCaseEvaluation:
    case_dir = DATASET_ROOT / case_id
    data = load_payment_case(case_id, case_dir)
    finding = (agent or PaymentReconciliationAgent()).reconcile(data)

    # Private boundary: the output above is already complete before labels are read.
    ground_truth = json.loads((case_dir / "ground_truth.json").read_text(encoding="utf-8"))
    expected_credit = _expected_approved_credit(ground_truth, bool(data.credits))
    actual_payment_decisions = {item.payment_id: item.decision for item in finding.payments}
    actual_credit_decisions = {item.credit_id: item.decision for item in finding.credits}
    expected_decisions = {
        **EXPECTED_PAYMENT_DECISIONS.get(case_id, {}),
        **EXPECTED_CREDIT_DECISIONS.get(case_id, {}),
    }
    actual_decisions = {**actual_payment_decisions, **actual_credit_decisions}
    decision_matches = sum(actual_decisions.get(item_id) == decision for item_id, decision in expected_decisions.items())
    citation_valid, citation_total = _citation_score(finding, case_dir)
    summary = finding.financial_summary
    return PaymentCaseEvaluation(
        case_id=case_id,
        split="holdout" if case_id in HOLDOUT_CASE_IDS else "dev",
        confirmed_paid_match=summary.verified_payments == _expected_paid(ground_truth),
        approved_credit_match=None if expected_credit is None else summary.approved_credits == expected_credit,
        arithmetic_match=summary.verified_outstanding == max(
            Decimal("0"), summary.invoice_amount - summary.verified_payments - summary.approved_credits
        ),
        decision_checks=len(expected_decisions),
        decision_matches=decision_matches,
        citation_total=citation_total,
        citation_valid=citation_valid,
    )


def run_payment_benchmark(output_path: Path | None = None) -> PaymentBenchmarkReport:
    evaluations = tuple(evaluate_case(case_id) for case_id in (*DEV_CASE_IDS, *HOLDOUT_CASE_IDS))
    credit_checks = [item.approved_credit_match for item in evaluations if item.approved_credit_match is not None]
    decision_checks = sum(item.decision_checks for item in evaluations)
    decision_matches = sum(item.decision_matches for item in evaluations)
    citation_total = sum(item.citation_total for item in evaluations)
    citation_valid = sum(item.citation_valid for item in evaluations)
    report = PaymentBenchmarkReport(
        agent="Payment Reconciliation Agent",
        dev_case_ids=DEV_CASE_IDS,
        holdout_case_ids=HOLDOUT_CASE_IDS,
        cases=evaluations,
        confirmed_paid_accuracy=sum(item.confirmed_paid_match for item in evaluations) / len(evaluations),
        approved_credit_accuracy=sum(bool(value) for value in credit_checks) / len(credit_checks),
        arithmetic_accuracy=sum(item.arithmetic_match for item in evaluations) / len(evaluations),
        decision_accuracy=decision_matches / decision_checks,
        citation_accuracy=citation_valid / citation_total,
        unsupported_claim_rate=(citation_total - citation_valid) / citation_total,
    )
    if output_path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(asdict(report), indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    artifact = PROJECT_ROOT / "artifacts" / "evaluations" / "payment" / "benchmark.json"
    print(json.dumps(asdict(run_payment_benchmark(artifact)), indent=2))

