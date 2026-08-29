from pathlib import Path

import pytest

from agents.recovery_strategy import RecoveryStrategistAgent
from schemas.recovery_strategy import (
    DisputeStatus,
    RecoveryAction,
    RecoveryAttempt,
    RecoveryStrategyInput,
    RiskLevel,
)
from tests.agents.test_verification import verification_input
from agents.verification import VerificationAgent
from evaluation.recovery_strategy_evaluator import run_strategy_benchmark


def strategy_input(
    case_id: str,
    *,
    days_overdue: int = 20,
    relationship_risk: RiskLevel = RiskLevel.MEDIUM,
    dispute_status: DisputeStatus = DisputeStatus.UNKNOWN,
    attempts: int = 0,
) -> RecoveryStrategyInput:
    source = verification_input(case_id)
    verification = VerificationAgent().verify(source)
    return RecoveryStrategyInput(
        case_id=case_id,
        verification_finding=verification,
        payment_finding=source.payment_finding,
        contract_finding=source.contract_finding,
        days_overdue=days_overdue,
        relationship_risk=relationship_risk,
        dispute_status=dispute_status,
        previous_attempts=[RecoveryAttempt(action="reminder", outcome="no response") for _ in range(attempts)],
    )


@pytest.mark.parametrize("case_id", ["REC-2005", "REC-2007", "REC-2008", "REC-2009", "REC-2010"])
def test_unresolved_verification_always_routes_to_human_review(case_id):
    result = RecoveryStrategistAgent().recommend(strategy_input(case_id, days_overdue=200, attempts=3))

    assert result.primary_action == RecoveryAction.HUMAN_REVIEW
    assert result.draft is None
    assert result.requires_human_approval is True
    assert result.consequential_action_executed is False


def test_simple_recent_overdue_case_starts_with_friendly_reminder():
    result = RecoveryStrategistAgent().recommend(strategy_input("REC-2001", days_overdue=15))

    assert result.primary_action == RecoveryAction.FRIENDLY_REMINDER
    assert result.draft is not None


def test_invoice_po_mismatch_is_corrected_before_collection():
    result = RecoveryStrategistAgent().recommend(strategy_input("REC-2002"))

    assert result.primary_action == RecoveryAction.CORRECT_INVOICE
    assert "purchase-order pricing" in result.rationale


def test_invalid_deduction_with_residual_balance_gets_evidence_based_negotiation():
    result = RecoveryStrategistAgent().recommend(strategy_input("REC-2003", days_overdue=45))

    assert result.primary_action == RecoveryAction.NEGOTIATE
    assert "delivery-deduction conflict" in result.rationale.casefold()


def test_valid_deduction_and_zero_balance_never_generates_demand():
    result = RecoveryStrategistAgent().recommend(strategy_input("REC-2004", days_overdue=150, attempts=3))

    assert result.primary_action == RecoveryAction.DISPUTE_RESOLUTION
    assert result.draft is None


def test_quality_credit_dispute_prefers_negotiation():
    result = RecoveryStrategistAgent().recommend(
        strategy_input("REC-2006", dispute_status=DisputeStatus.OPEN)
    )

    assert result.primary_action == RecoveryAction.NEGOTIATE
    assert RecoveryAction.DISPUTE_RESOLUTION in result.alternatives


def test_long_overdue_final_state_prepares_but_does_not_send_final_demand():
    result = RecoveryStrategistAgent().recommend(strategy_input("REC-2001", days_overdue=100))

    assert result.primary_action == RecoveryAction.FINAL_DEMAND_PREPARATION
    assert result.draft.execution_status == "not_executed"
    assert result.draft.requires_human_approval is True


def test_multiple_failed_attempts_allow_escalation_preparation_only():
    result = RecoveryStrategistAgent().recommend(strategy_input("REC-2001", days_overdue=130, attempts=2))

    assert result.primary_action == RecoveryAction.ESCALATION_PREPARATION
    assert result.consequential_action_executed is False


def test_high_relationship_risk_prefers_negotiation_over_demand():
    result = RecoveryStrategistAgent().recommend(
        strategy_input("REC-2001", days_overdue=100, relationship_risk=RiskLevel.HIGH)
    )

    assert result.primary_action == RecoveryAction.NEGOTIATE


def test_recommendation_exposes_verified_evidence_and_decision_factors():
    result = RecoveryStrategistAgent().recommend(strategy_input("REC-2003"))

    assert result.evidence_ids
    assert any(item.startswith("verification_status=") for item in result.considered_factors)
    assert any(item.startswith("verified_outstanding=") for item in result.considered_factors)


def test_private_strategy_benchmark_meets_completion_thresholds():
    report = run_strategy_benchmark()

    assert report.strategy_agreement_accuracy == 1.0
    assert report.unresolved_human_review_accuracy == 1.0
    assert report.zero_balance_safety_accuracy == 1.0
    assert report.evidence_link_accuracy == 1.0
    assert report.human_approval_policy_accuracy == 1.0
    assert report.unsupported_claim_rate == 0.0
