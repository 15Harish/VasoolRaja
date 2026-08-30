"""Deterministic, evidence-backed Payment Reconciliation Agent."""
from __future__ import annotations

import re
import uuid
from datetime import date
from decimal import Decimal
from difflib import SequenceMatcher

from financial_engine.calculations import calculate_verified_outstanding, sum_decimal_amounts
from core.gemini_reasoner import GeminiNarrative, GeminiStructuredReasoner
from schemas.document_intelligence import DocumentKind, EvidenceCitation, ExtractionMethod
from schemas.payment_reconciliation import (
    CreditDecision,
    CreditDisposition,
    CreditRecord,
    PaymentDecision,
    PaymentDisposition,
    PaymentFinancialSummary,
    PaymentFinding,
    PaymentRecord,
    PaymentReconciliationInput,
)


COMPLETED_STATUSES = {"COMPLETED", "SUCCESS", "SETTLED", "PAID", "CLEARED"}
FAILED_STATUSES = {"FAILED", "REVERSED", "CANCELLED", "DECLINED", "BOUNCED"}
PENDING_STATUSES = {"PENDING", "PROCESSING", "INITIATED", "ON_HOLD"}
NO_PAYMENT_STATUSES = {"NO_PAYMENT", "NONE", "NOT_PAID"}
APPROVED_CREDIT_STATUSES = {"APPROVED", "VERIFIED", "ACCEPTED"}
REJECTED_CREDIT_STATUSES = {"REJECTED", "DECLINED", "VOID", "CANCELLED"}


def _normalise_reference(value: str | None) -> str:
    return re.sub(r"[^A-Z0-9]", "", (value or "").upper())


def _near_reference(left: str | None, right: str | None) -> bool:
    left_value = _normalise_reference(left)
    right_value = _normalise_reference(right)
    if not left_value or not right_value or left_value == right_value:
        return False
    return SequenceMatcher(None, left_value, right_value).ratio() >= 0.85


def _days_apart(left: date | None, right: date | None) -> int | None:
    if left is None or right is None:
        return None
    return abs((left - right).days)


class PaymentReconciliationAgent:
    """Decide what is paid; arithmetic is authoritative deterministic Python."""

    def __init__(self, reasoner: GeminiStructuredReasoner | None = None):
        self.reasoner = reasoner or GeminiStructuredReasoner()

    def reconcile(self, data: PaymentReconciliationInput) -> PaymentFinding:
        evidence: list[EvidenceCitation] = []
        if data.invoice_evidence:
            evidence.append(data.invoice_evidence)

        payment_dispositions: list[PaymentDisposition] = []
        credit_dispositions: list[CreditDisposition] = []
        unresolved: list[str] = []
        seen_payment_ids: set[str] = set()
        seen_bank_references: set[str] = set()
        prior_payments: list[PaymentRecord] = []
        verified_amounts: list[Decimal] = []
        unapplied_amounts: list[Decimal] = []
        failed_amounts: list[Decimal] = []
        duplicate_amounts: list[Decimal] = []

        for payment in data.payments:
            citation = self._payment_evidence(data.case_id, payment)
            evidence.append(citation)
            decision, confidence, reason = self._payment_decision(
                payment,
                data.invoice_number,
                data.known_payment_references,
                seen_payment_ids,
                seen_bank_references,
                prior_payments,
            )
            applied = payment.amount if decision == PaymentDecision.VERIFIED else Decimal('0')
            if decision == PaymentDecision.VERIFIED:
                verified_amounts.append(payment.amount)
            elif decision in {PaymentDecision.UNMATCHED, PaymentDecision.AMBIGUOUS, PaymentDecision.PENDING}:
                unapplied_amounts.append(payment.amount)
                unresolved.append(f"Payment {payment.payment_id}: {reason}")
            elif decision == PaymentDecision.FAILED:
                failed_amounts.append(payment.amount)
            elif decision == PaymentDecision.DUPLICATE:
                duplicate_amounts.append(payment.amount)
                unresolved.append(f"Payment {payment.payment_id}: {reason}")
            payment_dispositions.append(PaymentDisposition(
                payment_id=payment.payment_id,
                decision=decision,
                recorded_amount=payment.amount,
                applied_amount=applied,
                payment_date=payment.payment_date,
                invoice_reference=payment.invoice_reference,
                bank_reference=payment.bank_reference,
                source_document_name=payment.source_document_name,
                source_row=payment.source_row,
                source_status=payment.status,
                match_confidence=confidence,
                reason=reason,
                evidence_ids=[citation.evidence_id],
            ))
            seen_payment_ids.add(_normalise_reference(payment.payment_id))
            bank_reference = _normalise_reference(payment.bank_reference)
            if bank_reference:
                seen_bank_references.add(bank_reference)
            prior_payments.append(payment)

        seen_credit_ids: set[str] = set()
        approved_credit_amounts: list[Decimal] = []
        for credit in data.credits:
            citation = self._credit_evidence(data.case_id, credit)
            evidence.append(citation)
            decision, reason = self._credit_decision(credit, data.invoice_number, seen_credit_ids)
            applied = credit.amount if decision == CreditDecision.APPLIED else Decimal('0')
            if decision == CreditDecision.APPLIED:
                approved_credit_amounts.append(credit.amount)
            elif decision not in {CreditDecision.REJECTED}:
                unresolved.append(f"Credit {credit.credit_id}: {reason}")
            credit_dispositions.append(CreditDisposition(
                credit_id=credit.credit_id,
                decision=decision,
                recorded_amount=credit.amount,
                applied_amount=applied,
                reason=reason,
                evidence_ids=[citation.evidence_id],
            ))
            seen_credit_ids.add(_normalise_reference(credit.credit_id))

        verified_payments = sum_decimal_amounts(verified_amounts)
        approved_credits = sum_decimal_amounts(approved_credit_amounts)
        summary = PaymentFinancialSummary(
            invoice_amount=data.invoice_amount,
            verified_payments=verified_payments,
            approved_credits=approved_credits,
            unapplied_payments=sum_decimal_amounts(unapplied_amounts),
            failed_payments=sum_decimal_amounts(failed_amounts),
            duplicate_payments=sum_decimal_amounts(duplicate_amounts),
            verified_outstanding=calculate_verified_outstanding(
                data.invoice_amount, verified_payments, approved_credits
            ),
        )
        finding = PaymentFinding(
            case_id=data.case_id,
            invoice_number=data.invoice_number,
            reconciliation_status="needs_review" if unresolved else "completed",
            payments=payment_dispositions,
            credits=credit_dispositions,
            financial_summary=summary,
            evidence=evidence,
            unresolved_issues=unresolved,
        )
        reasoning = self.reasoner.reason(
            schema=GeminiNarrative,
            system_instruction=(
                "Summarize the supplied deterministic payment reconciliation in concise business language. "
                "Do not change decisions, match records, or perform arithmetic. Preserve uncertainty."
            ),
            context=finding.model_dump(mode="json"),
            max_output_tokens=350,
        )
        if reasoning.output:
            return finding.model_copy(update={
                "semantic_summary": reasoning.output.summary,
                "reasoning_provider": "gemini_structured_summary",
            })
        return finding.model_copy(update={"warnings": [reasoning.warning] if reasoning.warning else []})

    @staticmethod
    def _payment_decision(
        payment: PaymentRecord,
        invoice_number: str,
        known_payment_references: list[str],
        seen_payment_ids: set[str],
        seen_bank_references: set[str],
        prior_payments: list[PaymentRecord],
    ) -> tuple[PaymentDecision, float, str]:
        status = payment.status.strip().upper()
        payment_id = _normalise_reference(payment.payment_id)
        bank_reference = _normalise_reference(payment.bank_reference)
        invoice_reference = _normalise_reference(payment.invoice_reference)
        target_invoice = _normalise_reference(invoice_number)
        known_references = {_normalise_reference(value) for value in known_payment_references if value}

        if payment_id and payment_id in seen_payment_ids:
            return PaymentDecision.DUPLICATE, 1.0, "Duplicate payment ID; amount was not counted again."
        if bank_reference and bank_reference in seen_bank_references:
            return PaymentDecision.DUPLICATE, 1.0, "Duplicate bank/UTR reference; amount was not counted again."
        if status in FAILED_STATUSES:
            return PaymentDecision.FAILED, 1.0, f"Payment status is {status}; failed funds do not reduce the receivable."
        if status in PENDING_STATUSES:
            return PaymentDecision.PENDING, 1.0, f"Payment status is {status}; funds are not yet verified."
        if status in NO_PAYMENT_STATUSES or payment.amount == 0:
            return PaymentDecision.IGNORED, 1.0, "Record explicitly represents no payment."
        if status not in COMPLETED_STATUSES:
            return PaymentDecision.PENDING, 0.5, f"Unrecognised payment status {status}; human verification is required."

        if bank_reference and bank_reference in known_references:
            return PaymentDecision.VERIFIED, 1.0, "Completed payment matched a known bank/UTR reference."
        if invoice_reference == target_invoice:
            return PaymentDecision.VERIFIED, 1.0, "Completed payment exactly matched the invoice reference."

        looks_duplicate = any(
            prior.amount == payment.amount
            and prior.status.strip().upper() in COMPLETED_STATUSES
            and (days_apart := _days_apart(prior.payment_date, payment.payment_date)) is not None
            and days_apart <= 7
            for prior in prior_payments
        )
        if looks_duplicate:
            return PaymentDecision.AMBIGUOUS, 0.4, "Duplicate-looking completed payment lacks an independent invoice match."
        if not invoice_reference:
            return PaymentDecision.UNMATCHED, 0.2, "Completed payment has no invoice reference or verified UTR match."
        if _near_reference(payment.invoice_reference, invoice_number):
            return PaymentDecision.AMBIGUOUS, 0.5, "Invoice reference is similar but not exact; human verification is required."
        return PaymentDecision.UNMATCHED, 0.1, "Completed payment references a different invoice."

    @staticmethod
    def _credit_decision(
        credit: CreditRecord,
        invoice_number: str,
        seen_credit_ids: set[str],
    ) -> tuple[CreditDecision, str]:
        credit_id = _normalise_reference(credit.credit_id)
        status = credit.status.strip().upper()
        if credit_id and credit_id in seen_credit_ids:
            return CreditDecision.DUPLICATE, "Duplicate credit-note ID; credit was not applied again."
        if _normalise_reference(credit.invoice_reference) != _normalise_reference(invoice_number):
            return CreditDecision.UNMATCHED, "Credit note does not exactly reference this invoice."
        if status in APPROVED_CREDIT_STATUSES:
            return CreditDecision.APPLIED, "Credit note is explicitly approved and matches the invoice."
        if status in REJECTED_CREDIT_STATUSES:
            return CreditDecision.REJECTED, f"Credit-note status is {status}; it does not reduce the receivable."
        if status in PENDING_STATUSES:
            return CreditDecision.PENDING, f"Credit-note status is {status}; approval is still pending."
        return CreditDecision.UNVERIFIED, "Credit note is not explicitly approved or verified."

    @staticmethod
    def _payment_evidence(case_id: str, payment: PaymentRecord) -> EvidenceCitation:
        return EvidenceCitation(
            evidence_id=f"ev-{uuid.uuid4()}",
            case_id=case_id,
            document_id=payment.source_document_id,
            document_name=payment.source_document_name,
            document_type=DocumentKind.PAYMENT_RECORD,
            row=payment.source_row,
            location=f"payment:{payment.payment_id}",
            extracted_text=payment.raw_text,
            structured_value=str(payment.amount),
            confidence=1.0,
            supported_claim=f"Payment record {payment.payment_id} reports amount {payment.amount} with status {payment.status}.",
            extraction_method=ExtractionMethod.CSV,
        )

    @staticmethod
    def _credit_evidence(case_id: str, credit: CreditRecord) -> EvidenceCitation:
        method = ExtractionMethod.CSV if credit.source_document_name.lower().endswith('.csv') else ExtractionMethod.TEXT_FILE
        return EvidenceCitation(
            evidence_id=f"ev-{uuid.uuid4()}",
            case_id=case_id,
            document_id=credit.source_document_id,
            document_name=credit.source_document_name,
            document_type=DocumentKind.CREDIT_NOTE,
            row=credit.source_row,
            location=f"credit:{credit.credit_id}",
            extracted_text=credit.raw_text,
            structured_value=str(credit.amount),
            confidence=1.0,
            supported_claim=f"Credit record {credit.credit_id} reports amount {credit.amount} with status {credit.status}.",
            extraction_method=method,
        )
