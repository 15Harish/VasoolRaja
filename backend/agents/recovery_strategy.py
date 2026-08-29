"""Conservative, evidence-backed Recovery Strategist Agent."""
from __future__ import annotations

from decimal import Decimal
from core.gemini_reasoner import GeminiNarrative, GeminiStructuredReasoner

from schemas.recovery_strategy import (
    DisputeStatus,
    RecoveryAction,
    RecoveryDraft,
    RecoveryRecommendation,
    RecoveryStrategyInput,
    RiskLevel,
)
from schemas.verification import VerificationStatus


UNRESOLVED_STATUSES = {
    VerificationStatus.CONFLICT_UNRESOLVED,
    VerificationStatus.INSUFFICIENT_EVIDENCE,
    VerificationStatus.HUMAN_REVIEW_REQUIRED,
}


class RecoveryStrategistAgent:
    """Recommend the least-destructive next action; never execute it."""

    def recommend(self, data: RecoveryStrategyInput) -> RecoveryRecommendation:
        if data.verification_finding.case_id != data.case_id:
            raise ValueError("Verification finding case_id mismatch")
        if data.payment_finding and data.payment_finding.case_id != data.case_id:
            raise ValueError("Payment finding case_id mismatch")
        if data.contract_finding and data.contract_finding.case_id != data.case_id:
            raise ValueError("Contract finding case_id mismatch")

        verification = data.verification_finding
        state = verification.financial_state
        evidence_ids = sorted({
            evidence_id for check in verification.checks for evidence_id in check.evidence_ids
        })
        factors = [
            f"verification_status={verification.status.value}",
            f"days_overdue={data.days_overdue}",
            f"relationship_risk={data.relationship_risk.value}",
            f"dispute_status={data.dispute_status.value}",
            f"previous_attempts={len(data.previous_attempts)}",
        ]
        if state:
            factors.extend([
                f"verified_outstanding={state.verified_outstanding}",
                f"verified_payments={state.verified_payments}",
                f"financial_state_final={state.is_final}",
            ])

        if verification.status in UNRESOLVED_STATUSES or state is None or not state.is_final:
            prerequisites = list(verification.missing_evidence) + list(verification.unresolved_conflicts)
            return self._recommendation(
                data,
                RecoveryAction.HUMAN_REVIEW,
                "Verification is unresolved or non-final. A consequential recovery step would require guessing, so the case must remain with a human reviewer.",
                1.0,
                evidence_ids,
                factors,
                prerequisites=prerequisites,
                alternatives=self._review_alternatives(verification),
            )

        outstanding = state.verified_outstanding
        if outstanding == 0:
            return self._recommendation(
                data,
                RecoveryAction.DISPUTE_RESOLUTION,
                "The independently verified balance is zero. Record the supported resolution and do not issue a payment demand.",
                0.99,
                evidence_ids,
                factors,
                alternatives=[],
            )

        subjects = {check.subject: check for check in verification.checks}
        if "invoice_po_pricing" in subjects:
            return self._recommendation(
                data,
                RecoveryAction.CORRECT_INVOICE,
                "The invoice and purchase-order pricing conflict was quantified from cited PO evidence. Correct the invoice before collection outreach.",
                0.98,
                evidence_ids,
                factors,
                alternatives=[RecoveryAction.PAYMENT_FOLLOWUP],
            )

        if "delivery_deduction" in subjects:
            return self._recommendation(
                data,
                RecoveryAction.NEGOTIATE,
                "The delivery-deduction conflict is evidence-resolved and a balance remains. Use the cited calculation in a focused negotiation before stronger collection steps.",
                0.92,
                evidence_ids,
                factors,
                alternatives=[RecoveryAction.PAYMENT_FOLLOWUP, RecoveryAction.DISPUTE_RESOLUTION],
            )

        if "credit_note_deduction" in subjects or data.dispute_status == DisputeStatus.OPEN:
            return self._recommendation(
                data,
                RecoveryAction.NEGOTIATE,
                "A supported commercial dispute or credit condition remains relevant. A documented negotiation is less destructive than immediate escalation.",
                0.9,
                evidence_ids,
                factors,
                alternatives=[RecoveryAction.DISPUTE_RESOLUTION, RecoveryAction.PAYMENT_FOLLOWUP],
            )

        if data.relationship_risk == RiskLevel.HIGH:
            return self._recommendation(
                data,
                RecoveryAction.NEGOTIATE,
                "The balance is verified, but relationship risk is high. Use a controlled negotiation before stronger recovery preparation.",
                0.86,
                evidence_ids,
                factors,
                alternatives=[RecoveryAction.PAYMENT_FOLLOWUP],
            )

        if data.days_overdue > 120 and len(data.previous_attempts) >= 2:
            return self._recommendation(
                data,
                RecoveryAction.ESCALATION_PREPARATION,
                "The balance is final, substantially overdue, and multiple prior attempts are recorded. Prepare escalation materials for human approval.",
                0.92,
                evidence_ids,
                factors,
                alternatives=[RecoveryAction.FINAL_DEMAND_PREPARATION, RecoveryAction.NEGOTIATE],
            )

        if data.days_overdue > 90:
            return self._recommendation(
                data,
                RecoveryAction.FINAL_DEMAND_PREPARATION,
                "The balance is final and more than 90 days overdue. Prepare a factual final-demand draft for review without sending it.",
                0.9,
                evidence_ids,
                factors,
                alternatives=[RecoveryAction.NEGOTIATE, RecoveryAction.PAYMENT_FOLLOWUP],
            )

        if state.verified_payments > 0:
            return self._recommendation(
                data,
                RecoveryAction.PAYMENT_FOLLOWUP,
                "A partial payment is verified and a balance remains. Follow up on the confirmed residual amount before escalating.",
                0.94,
                evidence_ids,
                factors,
                alternatives=[RecoveryAction.FRIENDLY_REMINDER, RecoveryAction.NEGOTIATE],
            )

        if data.days_overdue <= 30:
            return self._recommendation(
                data,
                RecoveryAction.FRIENDLY_REMINDER,
                "The balance is verified, recently overdue, and no payment is recorded. Begin with a relationship-preserving reminder.",
                0.95,
                evidence_ids,
                factors,
                alternatives=[RecoveryAction.PAYMENT_FOLLOWUP],
            )

        return self._recommendation(
            data,
            RecoveryAction.PAYMENT_FOLLOWUP,
            "The balance is verified and overdue. Request a concrete payment date before considering stronger action.",
            0.93,
            evidence_ids,
            factors,
            alternatives=[RecoveryAction.FRIENDLY_REMINDER, RecoveryAction.NEGOTIATE],
        )

    @staticmethod
    def _review_alternatives(verification) -> list[RecoveryAction]:
        alternatives: list[RecoveryAction] = []
        text = " ".join((*verification.missing_evidence, *verification.unresolved_conflicts)).casefold()
        if "contract" in text or "document" in text:
            alternatives.append(RecoveryAction.REQUEST_MISSING_DOCUMENT)
        if "payment" in text or "remittance" in text:
            alternatives.extend([RecoveryAction.RECONCILE_PAYMENT, RecoveryAction.REQUEST_PAYMENT_CONFIRMATION])
        return list(dict.fromkeys(alternatives))

    def _recommendation(
        self,
        data: RecoveryStrategyInput,
        action: RecoveryAction,
        rationale: str,
        confidence: float,
        evidence_ids: list[str],
        factors: list[str],
        prerequisites: list[str] | None = None,
        alternatives: list[RecoveryAction] | None = None,
    ) -> RecoveryRecommendation:
        finding = RecoveryRecommendation(
            case_id=data.case_id,
            primary_action=action,
            rationale=rationale,
            confidence=confidence,
            evidence_ids=evidence_ids,
            considered_factors=factors,
            prerequisites=prerequisites or [],
            alternatives=alternatives or [],
            draft=self._draft(data, action),
        )
        reasoning = self.reasoner.reason(
            schema=GeminiNarrative,
            system_instruction=(
                "Rewrite only the rationale of this preselected recovery recommendation in concise, "
                "professional business language. Do not change the action, figures, evidence, confidence, "
                "approval requirement, or execution status."
            ),
            context=finding.model_dump(mode="json"),
            max_output_tokens=300,
        )
        if reasoning.output:
            return finding.model_copy(update={
                "rationale": reasoning.output.summary,
                "reasoning_provider": "gemini_structured_language",
            })
        return finding.model_copy(update={"warnings": [reasoning.warning] if reasoning.warning else []})

    @staticmethod
    def _draft(data: RecoveryStrategyInput, action: RecoveryAction) -> RecoveryDraft | None:
        if action in {RecoveryAction.HUMAN_REVIEW, RecoveryAction.DISPUTE_RESOLUTION}:
            return None
        state = data.verification_finding.financial_state
        amount = state.verified_outstanding if state else Decimal("0")
        subjects = {
            RecoveryAction.CORRECT_INVOICE: "Invoice correction review",
            RecoveryAction.FRIENDLY_REMINDER: "Friendly payment reminder",
            RecoveryAction.PAYMENT_FOLLOWUP: "Follow-up on verified outstanding balance",
            RecoveryAction.NEGOTIATE: "Discussion of verified account balance",
            RecoveryAction.FINAL_DEMAND_PREPARATION: "Draft final payment request — approval required",
            RecoveryAction.ESCALATION_PREPARATION: "Draft escalation summary — approval required",
        }
        subject = subjects.get(action, "Recovery follow-up — approval required")
        body = (
            f"Hello,\n\nOur evidence review currently shows a verified outstanding principal balance of {amount}. "
            "Please review the supporting account records and confirm the payment or resolution plan. "
            "If you believe any evidence is missing, please identify it so the case can be reviewed.\n\n"
            "This draft must be reviewed and approved by an authorized person before any external use."
        )
        return RecoveryDraft(channel="email", subject=subject, body=body)
    def __init__(self, reasoner: GeminiStructuredReasoner | None = None):
        self.reasoner = reasoner or GeminiStructuredReasoner()
