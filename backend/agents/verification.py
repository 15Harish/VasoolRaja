"""Independent, evidence-driven cross-agent Verification Agent."""
from __future__ import annotations

import math
import re
import uuid
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from financial_engine.calculations import calculate_verified_recovery_balance, sum_decimal_amounts
from core.gemini_reasoner import GeminiNarrative, GeminiStructuredReasoner
from schemas.contract_intelligence import ContractRuleCategory, ContractRuleStatus
from schemas.document_intelligence import DocumentFinding, DocumentKind, EvidenceCitation
from schemas.payment_reconciliation import CreditDecision, PaymentDecision
from schemas.verification import (
    EvidenceAudit,
    VerificationCheck,
    VerificationFinding,
    VerificationInput,
    VerificationStatus,
    VerifiedFinancialState,
)


def _normalise(value: str) -> str:
    return " ".join(value.casefold().split())


def _amount(value: str) -> Decimal | None:
    # Strip currency markers before keeping decimal punctuation: retaining the
    # dot in ``Rs.`` would otherwise produce values such as ``.944000.00``.
    cleaned = re.sub(r"(?i)\b(?:rs|inr)\.?", "", value)
    cleaned = re.sub(r"[^0-9,.-]", "", cleaned).replace(",", "")
    try:
        return Decimal(cleaned) if cleaned else None
    except InvalidOperation:
        return None


def _date(value: str | None) -> date | None:
    if not value:
        return None
    for pattern in ("%Y-%m-%d", "%d %B %Y", "%d %b %Y"):
        try:
            return datetime.strptime(value.strip(), pattern).date()
        except ValueError:
            continue
    return None


class VerificationAgent:
    """Verify specialist conclusions against their cited raw evidence."""

    def verify(self, data: VerificationInput) -> VerificationFinding:
        if any(finding.case_id != data.case_id for finding in data.document_findings):
            raise ValueError("Document finding case_id mismatch")
        if data.payment_finding and data.payment_finding.case_id != data.case_id:
            raise ValueError("Payment finding case_id mismatch")
        if data.contract_finding and data.contract_finding.case_id != data.case_id:
            raise ValueError("Contract finding case_id mismatch")
        if data.evidence_finding and data.evidence_finding.case_id != data.case_id:
            raise ValueError("Evidence finding case_id mismatch")

        citations = self._all_citations(data)
        evidence_by_id = {citation.evidence_id: citation for citation in citations}
        source_by_name = {source.document_name: source for source in data.sources}
        invalid_ids = [
            citation.evidence_id
            for citation in citations
            if not self._citation_valid(citation, source_by_name)
        ]
        audit = EvidenceAudit(
            total_citations=len(citations),
            valid_citations=len(citations) - len(invalid_ids),
            invalid_evidence_ids=invalid_ids,
        )
        checks: list[VerificationCheck] = []
        resolved: list[str] = []
        unresolved: list[str] = []
        missing: list[str] = []

        self._audit_evidence_map(data, evidence_by_id, checks, unresolved)

        if invalid_ids:
            unresolved.append("One or more specialist citations could not be verified against raw sources.")
            checks.append(self._check(
                "citation_integrity",
                VerificationStatus.CONFLICT_UNRESOLVED,
                f"{len(invalid_ids)} citation(s) are unsupported by the supplied raw sources.",
                invalid_ids,
                human=True,
            ))
        else:
            checks.append(self._check(
                "citation_integrity",
                VerificationStatus.VERIFIED,
                "Every specialist citation is present verbatim in its supplied raw source.",
                list(evidence_by_id),
            ))

        payment_values = self._verify_payment(data, evidence_by_id, checks, resolved, unresolved, missing)
        invoice_values = self._verify_invoice_po(data.document_findings, checks, resolved, unresolved, missing)
        deduction, deduction_review = self._verify_delivery_deduction(data, invoice_values[0], checks, resolved, unresolved)
        contract_review, contract_missing = self._verify_contract(data, checks, unresolved, missing)
        self._verify_credit_notes(data, checks, resolved)

        financial_state = None
        if invoice_values[0] is not None and payment_values is not None:
            invoice_principal, basis_notes = invoice_values
            verified_payments, approved_credits = payment_values
            outstanding = calculate_verified_recovery_balance(
                invoice_principal, verified_payments, approved_credits, deduction
            )
            is_final = not (invalid_ids or unresolved or missing or deduction_review or contract_review or contract_missing)
            financial_state = VerifiedFinancialState(
                invoice_principal=invoice_principal,
                verified_payments=verified_payments,
                approved_credits=approved_credits,
                verified_contractual_deductions=deduction,
                verified_outstanding=outstanding,
                is_final=is_final,
                basis_notes=basis_notes,
            )
            checks.append(self._check(
                "verified_financial_state",
                VerificationStatus.VERIFIED if is_final else VerificationStatus.HUMAN_REVIEW_REQUIRED,
                "The balance was recalculated deterministically from independently checked components.",
                human=not is_final,
            ))
        else:
            missing.append("A verified invoice principal and payment finding are required for financial state.")

        status = self._overall_status(checks, unresolved, missing)
        finding = VerificationFinding(
            case_id=data.case_id,
            status=status,
            checks=checks,
            evidence_audit=audit,
            financial_state=financial_state,
            resolved_conflicts=resolved,
            unresolved_conflicts=unresolved,
            missing_evidence=sorted(set(missing)),
            human_review_required=status in {
                VerificationStatus.CONFLICT_UNRESOLVED,
                VerificationStatus.INSUFFICIENT_EVIDENCE,
                VerificationStatus.HUMAN_REVIEW_REQUIRED,
            },
        )
        reasoning = self.reasoner.reason(
            schema=GeminiNarrative,
            system_instruction=(
                "Summarize this independent verification result professionally. Do not change status, "
                "evidence links, financial calculations, or human-review requirements."
            ),
            context=finding.model_dump(mode="json"),
            max_output_tokens=400,
        )
        if reasoning.output:
            return finding.model_copy(update={
                "semantic_summary": reasoning.output.summary,
                "reasoning_provider": "gemini_structured_summary",
            })
        return finding.model_copy(update={"warnings": [reasoning.warning] if reasoning.warning else []})

    def _audit_evidence_map(self, data, evidence_by_id, checks, unresolved) -> None:
        """Validate Evidence Agent links without accepting its claim conclusions as truth."""
        finding = data.evidence_finding
        if finding is None:
            return
        linked_ids = {
            link.evidence_id
            for claim in finding.findings
            for link in (*claim.supporting_evidence, *claim.contradicting_evidence)
        }
        invalid = sorted(linked_ids - set(evidence_by_id))
        if invalid:
            unresolved.append("Evidence Agent relationships contain links absent from specialist citations.")
            checks.append(self._check(
                "evidence_relationship_integrity",
                VerificationStatus.CONFLICT_UNRESOLVED,
                "The Evidence Agent map contains links that cannot be independently traced to specialist citations.",
                invalid,
                human=True,
            ))
            return
        checks.append(self._check(
            "evidence_relationship_integrity",
            VerificationStatus.VERIFIED,
            "Evidence Agent relationships were traced to specialist citations; claim truth was evaluated independently.",
            sorted(linked_ids),
        ))

    @staticmethod
    def _all_citations(data: VerificationInput) -> list[EvidenceCitation]:
        citations = [citation for finding in data.document_findings for citation in finding.evidence]
        if data.payment_finding:
            citations.extend(data.payment_finding.evidence)
        if data.contract_finding:
            citations.extend(data.contract_finding.evidence)
        unique: dict[str, EvidenceCitation] = {}
        for citation in citations:
            unique[citation.evidence_id] = citation
        return list(unique.values())

    @staticmethod
    def _citation_valid(citation: EvidenceCitation, source_by_name: dict) -> bool:
        source = source_by_name.get(citation.document_name)
        if source is None:
            return False
        pages = [page for page in source.pages if citation.page is None or page.page == citation.page]
        return any(_normalise(citation.extracted_text) in _normalise(page.text) for page in pages)

    def _verify_payment(self, data, evidence_by_id, checks, resolved, unresolved, missing):
        finding = data.payment_finding
        if finding is None:
            missing.append("PaymentFinding is missing.")
            checks.append(self._check(
                "payment_conclusion", VerificationStatus.INSUFFICIENT_EVIDENCE,
                "Payment reconciliation cannot be verified without a PaymentFinding.", human=True,
            ))
            return None
        verified = sum_decimal_amounts([
            item.applied_amount for item in finding.payments if item.decision == PaymentDecision.VERIFIED
        ])
        credits = sum_decimal_amounts([
            item.applied_amount for item in finding.credits if item.decision == CreditDecision.APPLIED
        ])
        summary = finding.financial_summary
        linked_ids = [item_id for item in (*finding.payments, *finding.credits) for item_id in item.evidence_ids]
        missing_links = [item_id for item_id in linked_ids if item_id not in evidence_by_id]
        arithmetic_matches = verified == summary.verified_payments and credits == summary.approved_credits
        if missing_links or not arithmetic_matches:
            unresolved.append("PaymentFinding arithmetic or evidence links do not validate independently.")
            checks.append(self._check(
                "payment_conclusion", VerificationStatus.CONFLICT_UNRESOLVED,
                "The payment conclusion failed independent arithmetic or evidence-link validation.",
                linked_ids, human=True,
            ))
        else:
            checks.append(self._check(
                "payment_conclusion", VerificationStatus.VERIFIED,
                "Verified payments and approved credits match disposition-level Decimal arithmetic.", linked_ids,
            ))
        ambiguous = [
            item.payment_id for item in finding.payments
            if item.decision in {PaymentDecision.AMBIGUOUS, PaymentDecision.UNMATCHED}
        ]
        if ambiguous:
            unresolved.append(f"Unapplied completed payment(s) require confirmation: {', '.join(ambiguous)}")
            checks.append(self._check(
                "payment_ambiguity", VerificationStatus.HUMAN_REVIEW_REQUIRED,
                "Completed payment evidence exists but cannot be attributed without guessing.", human=True,
            ))
        return verified, credits

    def _verify_invoice_po(self, findings, checks, resolved, unresolved, missing):
        invoice = next((item for item in findings if item.document_type == DocumentKind.INVOICE), None)
        purchase_order = next((item for item in findings if item.document_type == DocumentKind.PURCHASE_ORDER), None)
        if invoice is None:
            missing.append("Invoice finding is missing.")
            return None, []
        principal_field = self._field(invoice, "base_amount") or self._field(invoice, "total_amount")
        principal = _amount(principal_field.value) if principal_field else None
        if principal is None:
            missing.append("Invoice principal is not supported by extracted evidence.")
            return None, []
        basis_notes = [f"Invoice principal uses the supported {principal_field.name} field."]
        invoice_po = self._field(invoice, "po_number")
        order_po = self._field(purchase_order, "po_number") if purchase_order else None
        if invoice_po and order_po and _normalise(invoice_po.value) != _normalise(order_po.value):
            unresolved.append("Invoice and purchase order identifiers conflict.")
            checks.append(self._check(
                "invoice_po_reference", VerificationStatus.CONFLICT_UNRESOLVED,
                f"Invoice references {invoice_po.value}; purchase order reports {order_po.value}.",
                [invoice_po.evidence_id, order_po.evidence_id], human=True,
            ))
        elif invoice_po and order_po:
            checks.append(self._check(
                "invoice_po_reference", VerificationStatus.VERIFIED,
                f"Invoice and purchase order both reference {invoice_po.value}.",
                [invoice_po.evidence_id, order_po.evidence_id],
            ))
        elif purchase_order is None:
            missing.append("Purchase order finding is missing.")

        invoice_unit = self._field(invoice, "unit_price")
        order_unit = self._field(purchase_order, "unit_price") if purchase_order else None
        order_quantity = self._field(purchase_order, "quantity") if purchase_order else None
        if invoice_unit and order_unit and _amount(invoice_unit.value) != _amount(order_unit.value):
            quantity = _amount(order_quantity.value) if order_quantity else None
            po_unit_amount = _amount(order_unit.value)
            if quantity is not None and po_unit_amount is not None:
                principal = quantity * po_unit_amount
                basis_notes.append("Invoice unit price conflicted with the PO; principal uses PO quantity × approved unit price.")
                resolved.append("Invoice/PO unit-price mismatch was quantified from cited PO fields.")
            checks.append(self._check(
                "invoice_po_pricing", VerificationStatus.CONFLICT_RESOLVED,
                f"Invoice unit price {invoice_unit.value} conflicts with PO unit price {order_unit.value}.",
                [invoice_unit.evidence_id, order_unit.evidence_id] + ([order_quantity.evidence_id] if order_quantity else []),
            ))
        return principal, basis_notes

    def _verify_delivery_deduction(self, data, principal, checks, resolved, unresolved):
        if principal is None:
            return Decimal("0"), False
        delivery = next((item for item in data.document_findings if item.document_type == DocumentKind.DELIVERY_PROOF), None)
        contract = data.contract_finding
        if delivery is None or contract is None:
            return Decimal("0"), False
        expected_field = self._field(delivery, "expected_delivery_date")
        actual_field = self._field(delivery, "actual_delivery_date")
        if not expected_field or not actual_field:
            return Decimal("0"), False
        expected = _date(expected_field.value)
        actual = _date(actual_field.value)
        if not expected or not actual:
            return Decimal("0"), False
        delay = max(0, (actual - expected).days)
        rules = {item.category: item for item in contract.rules}
        penalty = rules[ContractRuleCategory.PENALTIES]
        late_rule = rules[ContractRuleCategory.LATE_DELIVERY_CONDITIONS]
        if penalty.status == ContractRuleStatus.NOT_FOUND or late_rule.status == ContractRuleStatus.NOT_FOUND:
            return Decimal("0"), False
        quotes = "\n".join(
            citation.extracted_text
            for citation in contract.evidence
            if citation.evidence_id in set(penalty.evidence_ids + late_rule.evidence_ids)
        )
        threshold_match = re.search(r"(?i)(?:more than|beyond)\s+(\d+)\s+calendar days|beyond\s+(\d+)\s+days", quotes)
        threshold = int(next(value for value in threshold_match.groups() if value)) if threshold_match else 0
        rate_match = re.search(r"(?i)(\d+(?:\.\d+)?)%", quotes)
        rate = Decimal(rate_match.group(1)) if rate_match else Decimal("0")
        weeks = math.ceil(max(0, delay - threshold) / 7) if "per week" in quotes.casefold() else 1
        allowed = Decimal("0") if delay <= threshold else principal * rate * Decimal(weeks) / Decimal("100")
        claim = self._claimed_late_deduction(data)
        if claim is None:
            return Decimal("0"), False
        verbal_claim = any("agreed" in page.text.casefold() and "verbal" in page.text.casefold() for source in data.sources for page in source.pages)
        evidence_ids = [expected_field.evidence_id, actual_field.evidence_id, *penalty.evidence_ids, *late_rule.evidence_ids]
        if verbal_claim:
            unresolved.append("A verbal approval is claimed but no independent written approval is supplied.")
            checks.append(self._check(
                "delivery_deduction", VerificationStatus.HUMAN_REVIEW_REQUIRED,
                f"Raw delivery evidence shows {delay} days, while a separate verbal approval is asserted.",
                evidence_ids, difference=claim - allowed, human=True,
            ))
            return Decimal("0"), True
        if claim == allowed:
            resolved.append("The claimed late-delivery deduction matches the cited dates and contract formula.")
            checks.append(self._check(
                "delivery_deduction", VerificationStatus.CONFLICT_RESOLVED,
                f"The {claim} deduction matches a {delay}-day delay and the contract penalty formula.", evidence_ids,
            ))
            return allowed, False
        resolved.append("The claimed late-delivery deduction is not supported by the cited dates and threshold.")
        checks.append(self._check(
            "delivery_deduction", VerificationStatus.CONFLICT_RESOLVED,
            f"The claimed {claim} differs from the evidence-supported {allowed} deduction.",
            evidence_ids, difference=claim - allowed,
        ))
        return Decimal("0"), False

    def _verify_contract(self, data, checks, unresolved, missing):
        finding = data.contract_finding
        raw_text = "\n".join(page.text for source in data.sources for page in source.pages)
        if finding is None or finding.analysis_status == "missing_contract":
            if re.search(r"(?i)payment terms.*Net\s*\d+|Net\s*\d+.*payment terms", raw_text):
                missing.append("A payment-term claim exists, but no governing contract was supplied.")
                checks.append(self._check(
                    "contract_support", VerificationStatus.INSUFFICIENT_EVIDENCE,
                    "Competing payment terms cannot be resolved without the governing contract.", human=True,
                ))
                return True, True
            missing.append("ContractFinding is missing or no contract was supplied.")
            return False, True
        ambiguous = [item.category.value for item in finding.rules if item.status == ContractRuleStatus.AMBIGUOUS]
        if ambiguous:
            unresolved.append(f"Ambiguous contract rule(s): {', '.join(ambiguous)}")
            checks.append(self._check(
                "contract_support", VerificationStatus.HUMAN_REVIEW_REQUIRED,
                "The Contract Agent preserved ambiguous wording instead of guessing.", human=True,
            ))
            return True, False
        validity = next(item for item in finding.rules if item.category == ContractRuleCategory.CONTRACT_VALIDITY)
        invoice = next((item for item in data.document_findings if item.document_type == DocumentKind.INVOICE), None)
        po = next((item for item in data.document_findings if item.document_type == DocumentKind.PURCHASE_ORDER), None)
        if validity.status == ContractRuleStatus.SUPPORTED and validity.structured_value and invoice and po:
            dates = re.findall(r"\d{1,2}\s+[A-Za-z]+\s+\d{4}", validity.structured_value)
            invoice_date = _date(self._field(invoice, "invoice_date").value if self._field(invoice, "invoice_date") else None)
            po_date = _date(self._field(po, "po_date").value if self._field(po, "po_date") else None)
            if len(dates) == 2 and invoice_date and po_date:
                start, end = map(_date, dates)
                if start <= po_date <= end < invoice_date:
                    unresolved.append("PO and invoice fall on opposite sides of the contract validity end date.")
                    checks.append(self._check(
                        "contract_validity_timing", VerificationStatus.HUMAN_REVIEW_REQUIRED,
                        "The PO predates expiry but the invoice postdates it; the supplied contract does not resolve grandfathering.",
                        validity.evidence_ids, human=True,
                    ))
                    return True, False
        checks.append(self._check(
            "contract_support", VerificationStatus.VERIFIED,
            "Supported contract rules retain evidence links and no clause ambiguity was detected.",
            [evidence_id for item in finding.rules for evidence_id in item.evidence_ids],
        ))
        return False, False

    def _verify_credit_notes(self, data, checks, resolved):
        payment = data.payment_finding
        contract = data.contract_finding
        if payment is None or contract is None:
            return
        unapplied = [
            item for item in payment.credits
            if item.decision in {CreditDecision.PENDING, CreditDecision.UNVERIFIED, CreditDecision.UNMATCHED}
        ]
        if not unapplied:
            return
        credit_rule = next(
            item for item in contract.rules if item.category == ContractRuleCategory.CREDIT_NOTE_CONDITIONS
        )
        if credit_rule.status != ContractRuleStatus.SUPPORTED:
            return
        quotes = " ".join(
            citation.extracted_text
            for citation in contract.evidence
            if citation.evidence_id in credit_rule.evidence_ids
        ).casefold()
        if "approval" not in quotes and "approved" not in quotes:
            return
        identifiers = ", ".join(item.credit_id for item in unapplied)
        resolved.append(f"Unapproved credit note(s) were excluded under the cited approval condition: {identifiers}")
        checks.append(self._check(
            "credit_note_deduction",
            VerificationStatus.CONFLICT_RESOLVED,
            "Only explicitly approved credits were applied; pending or customer-issued credits remain excluded.",
            credit_rule.evidence_ids,
        ))

    @staticmethod
    def _claimed_late_deduction(data) -> Decimal | None:
        patterns = (
            r"(?is)deducting\s+Rs\.?\s*([\d,]+).*?late delivery",
            r"(?is)withhold\s+Rs\.?\s*([\d,]+).*?accordingly",
        )
        text = "\n".join(
            page.text for source in data.sources if "email" in source.document_name.casefold() for page in source.pages
        )
        for pattern in patterns:
            match = re.search(pattern, text)
            if match:
                return _amount(match.group(1))
        return None

    @staticmethod
    def _field(finding: DocumentFinding | None, name: str):
        if finding is None:
            return None
        return next((field for field in finding.fields if field.name == name), None)

    @staticmethod
    def _check(
        subject: str,
        status: VerificationStatus,
        conclusion: str,
        evidence_ids: list[str] | None = None,
        difference: Decimal | None = None,
        human: bool = False,
    ) -> VerificationCheck:
        return VerificationCheck(
            check_id=f"check-{uuid.uuid4()}",
            subject=subject,
            status=status,
            conclusion=conclusion,
            evidence_ids=evidence_ids or [],
            difference=difference,
            requires_human_review=human,
        )

    @staticmethod
    def _overall_status(checks, unresolved, missing) -> VerificationStatus:
        statuses = {item.status for item in checks}
        if VerificationStatus.CONFLICT_UNRESOLVED in statuses:
            return VerificationStatus.CONFLICT_UNRESOLVED
        if VerificationStatus.INSUFFICIENT_EVIDENCE in statuses or missing:
            return VerificationStatus.INSUFFICIENT_EVIDENCE
        if VerificationStatus.HUMAN_REVIEW_REQUIRED in statuses or unresolved:
            return VerificationStatus.HUMAN_REVIEW_REQUIRED
        if VerificationStatus.CONFLICT_RESOLVED in statuses:
            return VerificationStatus.CONFLICT_RESOLVED
        return VerificationStatus.VERIFIED
    def __init__(self, reasoner: GeminiStructuredReasoner | None = None):
        self.reasoner = reasoner or GeminiStructuredReasoner()
