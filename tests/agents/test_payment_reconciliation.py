from datetime import date
from decimal import Decimal
from pathlib import Path

from agents.payment_reconciliation import PaymentReconciliationAgent
from evaluation.payment_evaluator import run_payment_benchmark
from payment_processing.loader import load_payment_case
from schemas.payment_reconciliation import (
    CreditDecision,
    CreditRecord,
    PaymentDecision,
    PaymentRecord,
    PaymentReconciliationInput,
)


ROOT = Path(__file__).resolve().parents[2]
RECOVER_OS = ROOT / "demo_data" / "source" / "RecoverOS_Dataset" / "cases"


def payment(
    payment_id: str,
    amount: str,
    *,
    status: str = "COMPLETED",
    invoice_reference: str | None = "INV-1",
    bank_reference: str | None = None,
    payment_date: date | None = date(2026, 7, 1),
) -> PaymentRecord:
    raw = f"{payment_id},{payment_date},{amount},{invoice_reference or ''},{bank_reference or ''},{status}"
    return PaymentRecord(
        payment_id=payment_id,
        amount=Decimal(amount),
        payment_date=payment_date,
        invoice_reference=invoice_reference,
        bank_reference=bank_reference,
        status=status,
        source_document_id="payments-doc",
        source_document_name="payments.csv",
        source_row=2,
        raw_text=raw,
    )


def credit(credit_id: str, amount: str, status: str, reference: str = "INV-1") -> CreditRecord:
    raw = f"{credit_id},2026-07-01,{reference},{amount},adjustment,{status}"
    return CreditRecord(
        credit_id=credit_id,
        amount=Decimal(amount),
        credit_date=date(2026, 7, 1),
        invoice_reference=reference,
        status=status,
        reason="adjustment",
        source_document_id="credits-doc",
        source_document_name="credit_notes.csv",
        source_row=2,
        raw_text=raw,
    )


def reconcile(*, payments=None, credits=None, known=None, invoice_amount="1000"):
    return PaymentReconciliationAgent().reconcile(PaymentReconciliationInput(
        case_id="CASE-1",
        invoice_number="INV-1",
        invoice_amount=Decimal(invoice_amount),
        payments=payments or [],
        credits=credits or [],
        known_payment_references=known or [],
    ))


def test_partial_payment_is_applied_with_exact_decimal_arithmetic():
    result = reconcile(payments=[payment("PAY-1", "300.10")], invoice_amount="1000.30")

    assert result.payments[0].decision == PaymentDecision.VERIFIED
    assert result.financial_summary.verified_payments == Decimal("300.10")
    assert result.financial_summary.verified_outstanding == Decimal("700.20")
    assert result.reconciliation_status == "completed"


def test_failed_wrong_and_missing_references_never_reduce_receivable():
    result = reconcile(payments=[
        payment("FAILED-1", "100", status="FAILED"),
        payment("WRONG-1", "200", invoice_reference="INV-OTHER"),
        payment("MISSING-1", "300", invoice_reference=None),
    ])

    assert [item.decision for item in result.payments] == [
        PaymentDecision.FAILED,
        PaymentDecision.UNMATCHED,
        PaymentDecision.UNMATCHED,
    ]
    assert result.financial_summary.verified_payments == 0
    assert result.financial_summary.failed_payments == 100
    assert result.financial_summary.unapplied_payments == 500
    assert result.financial_summary.verified_outstanding == 1000


def test_known_utr_can_verify_a_completed_payment_without_invoice_reference():
    result = reconcile(
        payments=[payment("PAY-UTR", "400", invoice_reference=None, bank_reference="UTR-123")],
        known=["utr 123"],
    )

    assert result.payments[0].decision == PaymentDecision.VERIFIED
    assert result.financial_summary.verified_payments == 400


def test_duplicate_payment_id_and_utr_are_not_double_counted():
    result = reconcile(payments=[
        payment("PAY-1", "100", bank_reference="UTR-A"),
        payment("PAY-1", "100", bank_reference="UTR-B"),
        payment("PAY-3", "100", bank_reference="UTR-A"),
    ])

    assert [item.decision for item in result.payments] == [
        PaymentDecision.VERIFIED,
        PaymentDecision.DUPLICATE,
        PaymentDecision.DUPLICATE,
    ]
    assert result.financial_summary.verified_payments == 100
    assert result.financial_summary.duplicate_payments == 200


def test_duplicate_looking_unmatched_payment_is_held_for_review():
    result = reconcile(payments=[
        payment("PAY-1", "250", invoice_reference="INV-1", payment_date=date(2026, 7, 1)),
        payment("PAY-2", "250", invoice_reference=None, payment_date=date(2026, 7, 2)),
    ])

    assert result.payments[1].decision == PaymentDecision.AMBIGUOUS
    assert result.payments[1].applied_amount == 0
    assert result.reconciliation_status == "needs_review"


def test_only_explicitly_approved_matching_credit_reduces_receivable():
    result = reconcile(credits=[
        credit("CN-1", "50", "APPROVED"),
        credit("CN-2", "60", "PENDING"),
        credit("CN-3", "70", "CUSTOMER-ISSUED"),
        credit("CN-4", "80", "VERIFIED", "INV-OTHER"),
        credit("CN-1", "50", "APPROVED"),
    ])

    assert [item.decision for item in result.credits] == [
        CreditDecision.APPLIED,
        CreditDecision.PENDING,
        CreditDecision.UNVERIFIED,
        CreditDecision.UNMATCHED,
        CreditDecision.DUPLICATE,
    ]
    assert result.financial_summary.approved_credits == 50
    assert result.financial_summary.verified_outstanding == 950


def test_no_payment_record_is_ignored():
    result = reconcile(payments=[payment("NO-PAY", "0", status="NO_PAYMENT", invoice_reference=None)])

    assert result.payments[0].decision == PaymentDecision.IGNORED
    assert result.reconciliation_status == "completed"


def test_loader_and_agent_handle_rec_2005_raw_documents_without_ground_truth():
    data = load_payment_case("REC-2005", RECOVER_OS / "REC-2005")
    result = PaymentReconciliationAgent().reconcile(data)

    assert result.financial_summary.verified_payments == 300_000
    assert result.financial_summary.unapplied_payments == 315_000
    assert result.financial_summary.failed_payments == 100_000
    assert [item.decision for item in result.payments] == [
        PaymentDecision.UNMATCHED,
        PaymentDecision.VERIFIED,
        PaymentDecision.FAILED,
        PaymentDecision.VERIFIED,
    ]
    assert all(item.evidence_ids for item in result.payments)


def test_loader_applies_only_approved_credit_in_rec_2006():
    data = load_payment_case("REC-2006", RECOVER_OS / "REC-2006")
    result = PaymentReconciliationAgent().reconcile(data)

    assert result.financial_summary.verified_payments == 925_000
    assert result.financial_summary.approved_credits == 25_000
    assert {item.credit_id: item.decision for item in result.credits} == {
        "CN-001": CreditDecision.PENDING,
        "CN-002": CreditDecision.APPLIED,
    }


def test_customer_issued_credit_in_rec_2010_is_not_applied():
    data = load_payment_case("REC-2010", RECOVER_OS / "REC-2010")
    result = PaymentReconciliationAgent().reconcile(data)

    assert result.financial_summary.verified_payments == 940_000
    assert result.financial_summary.approved_credits == 0
    assert result.credits[0].decision == CreditDecision.UNVERIFIED


def test_private_payment_benchmark_meets_completion_thresholds():
    report = run_payment_benchmark()

    assert report.confirmed_paid_accuracy == 1.0
    assert report.approved_credit_accuracy == 1.0
    assert report.arithmetic_accuracy == 1.0
    assert report.decision_accuracy == 1.0
    assert report.citation_accuracy == 1.0
    assert report.unsupported_claim_rate == 0.0
