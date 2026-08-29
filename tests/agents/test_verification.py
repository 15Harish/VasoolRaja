from decimal import Decimal
from pathlib import Path

import pytest

from agents.contract_intelligence import ContractIntelligenceAgent
from agents.document_intelligence import DocumentIntelligenceAgent
from agents.payment_reconciliation import PaymentReconciliationAgent
from agents.verification import VerificationAgent
from contract_processing.loader import contract_paths
from evaluation.verification_evaluator import run_verification_benchmark
from payment_processing.loader import load_payment_case
from schemas.verification import VerificationInput, VerificationStatus
from verification_processing.loader import raw_case_paths, source_snapshots


ROOT = Path(__file__).resolve().parents[2]
CASES = ROOT / "demo_data" / "source" / "RecoverOS_Dataset" / "cases"


def verification_input(case_id: str) -> VerificationInput:
    case_dir = CASES / case_id
    paths = raw_case_paths(case_dir)
    return VerificationInput(
        case_id=case_id,
        document_findings=DocumentIntelligenceAgent().analyze_many(case_id, paths).findings,
        payment_finding=PaymentReconciliationAgent().reconcile(load_payment_case(case_id, case_dir)),
        contract_finding=ContractIntelligenceAgent().analyze_paths(case_id, contract_paths(case_dir)),
        sources=source_snapshots(paths),
    )


@pytest.mark.parametrize(("case_id", "status", "outstanding"), [
    ("REC-2001", VerificationStatus.VERIFIED, Decimal("1000000")),
    ("REC-2002", VerificationStatus.CONFLICT_RESOLVED, Decimal("800000")),
    ("REC-2003", VerificationStatus.CONFLICT_RESOLVED, Decimal("100000")),
    ("REC-2004", VerificationStatus.CONFLICT_RESOLVED, Decimal("0")),
    ("REC-2005", VerificationStatus.HUMAN_REVIEW_REQUIRED, Decimal("700000")),
    ("REC-2006", VerificationStatus.CONFLICT_RESOLVED, Decimal("50000")),
    ("REC-2007", VerificationStatus.HUMAN_REVIEW_REQUIRED, Decimal("600000")),
    ("REC-2008", VerificationStatus.HUMAN_REVIEW_REQUIRED, Decimal("500000")),
    ("REC-2009", VerificationStatus.INSUFFICIENT_EVIDENCE, Decimal("1000000")),
    ("REC-2010", VerificationStatus.HUMAN_REVIEW_REQUIRED, Decimal("60000")),
])
def test_verification_dataset_scenarios(case_id, status, outstanding):
    result = VerificationAgent().verify(verification_input(case_id))

    assert result.status == status
    assert result.financial_state is not None
    assert result.financial_state.verified_outstanding == outstanding
    assert result.evidence_audit.valid_citations == result.evidence_audit.total_citations


def test_valid_delivery_deduction_is_recalculated_deterministically():
    result = VerificationAgent().verify(verification_input("REC-2004"))

    assert result.financial_state.verified_contractual_deductions == 40_000
    check = next(item for item in result.checks if item.subject == "delivery_deduction")
    assert check.status == VerificationStatus.CONFLICT_RESOLVED
    assert check.difference is None


def test_invalid_delivery_deduction_stays_recoverable():
    result = VerificationAgent().verify(verification_input("REC-2003"))

    assert result.financial_state.verified_contractual_deductions == 0
    assert result.financial_state.verified_outstanding == 100_000
    check = next(item for item in result.checks if item.subject == "delivery_deduction")
    assert check.difference == 100_000


def test_invoice_po_price_conflict_uses_cited_po_principal():
    result = VerificationAgent().verify(verification_input("REC-2002"))

    assert result.financial_state.invoice_principal == 800_000
    assert any(item.subject == "invoice_po_pricing" for item in result.checks)


def test_pending_credit_conflict_is_resolved_without_applying_it():
    result = VerificationAgent().verify(verification_input("REC-2006"))

    assert result.financial_state.approved_credits == 25_000
    assert any(item.subject == "credit_note_deduction" for item in result.checks)
    assert any("CN-001" in item for item in result.resolved_conflicts)


def test_unresolved_payment_is_never_guessed_into_verified_total():
    result = VerificationAgent().verify(verification_input("REC-2008"))

    assert result.financial_state.verified_payments == 500_000
    assert result.financial_state.is_final is False
    assert result.human_review_required is True


def test_private_verification_benchmark_meets_completion_thresholds():
    report = run_verification_benchmark()

    assert report.status_accuracy == 1.0
    assert report.verified_outstanding_accuracy == 1.0
    assert report.arithmetic_accuracy == 1.0
    assert report.human_escalation_accuracy == 1.0
    assert report.citation_accuracy == 1.0
    assert report.unsupported_claim_rate == 0.0
