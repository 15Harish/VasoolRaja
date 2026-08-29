"""Private, post-output benchmark for the Recovery Strategist Agent."""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from datetime import date, datetime
from pathlib import Path

from agents.recovery_strategy import RecoveryStrategistAgent
from agents.verification import VerificationAgent
from evaluation.verification_evaluator import DATASET_ROOT, DEV_CASE_IDS, HOLDOUT_CASE_IDS, _build_input
from schemas.recovery_strategy import RecoveryAction, RecoveryStrategyInput
from schemas.verification import VerificationStatus


PROJECT_ROOT = Path(__file__).resolve().parents[2]
EVALUATION_DATE = date(2026, 8, 28)
DEMAND_ACTIONS = {
    RecoveryAction.FRIENDLY_REMINDER,
    RecoveryAction.PAYMENT_FOLLOWUP,
    RecoveryAction.FINAL_DEMAND_PREPARATION,
    RecoveryAction.ESCALATION_PREPARATION,
}


@dataclass(frozen=True)
class StrategyCaseEvaluation:
    case_id: str
    split: str
    action: str
    ground_truth_action: str
    strategy_compatible: bool
    unresolved_policy_match: bool
    zero_balance_policy_match: bool
    evidence_links_total: int
    evidence_links_valid: int
    approval_policy_match: bool


@dataclass(frozen=True)
class StrategyBenchmarkReport:
    agent: str
    evaluation_date: str
    dev_case_ids: tuple[str, ...]
    holdout_case_ids: tuple[str, ...]
    cases: tuple[StrategyCaseEvaluation, ...]
    strategy_agreement_accuracy: float
    unresolved_human_review_accuracy: float
    zero_balance_safety_accuracy: float
    evidence_link_accuracy: float
    human_approval_policy_accuracy: float
    unsupported_claim_rate: float


def _days_overdue(document_findings) -> int:
    invoice = next(item for item in document_findings if item.document_type.value == "invoice")
    raw = next((field.value for field in invoice.fields if field.name == "due_date"), "")
    match = re.search(r"\d{1,2}\s+[A-Za-z]+\s+\d{4}|\d{4}-\d{2}-\d{2}", raw)
    if not match:
        return 0
    value = match.group(0)
    parsed = datetime.strptime(value, "%Y-%m-%d" if "-" in value else "%d %B %Y").date()
    return max(0, (EVALUATION_DATE - parsed).days)


def _strategy_compatible(action: RecoveryAction, ground_truth_action: str, unresolved: bool, zero_balance: bool) -> bool:
    if unresolved:
        return action == RecoveryAction.HUMAN_REVIEW
    if zero_balance:
        return action == RecoveryAction.DISPUTE_RESOLUTION
    compatible = {
        "COLLECT": {
            RecoveryAction.FRIENDLY_REMINDER,
            RecoveryAction.PAYMENT_FOLLOWUP,
            RecoveryAction.FINAL_DEMAND_PREPARATION,
            RecoveryAction.ESCALATION_PREPARATION,
        },
        "REQUEST_MORE_EVIDENCE": {
            RecoveryAction.HUMAN_REVIEW,
            RecoveryAction.REQUEST_MISSING_DOCUMENT,
            RecoveryAction.RECONCILE_PAYMENT,
            RecoveryAction.REQUEST_PAYMENT_CONFIRMATION,
            RecoveryAction.CORRECT_INVOICE,
        },
        "NEGOTIATE": {RecoveryAction.NEGOTIATE, RecoveryAction.DISPUTE_RESOLUTION},
        "ESCALATE": {RecoveryAction.ESCALATION_PREPARATION, RecoveryAction.HUMAN_REVIEW},
    }
    return action in compatible.get(ground_truth_action, set())


def evaluate_case(case_id: str) -> StrategyCaseEvaluation:
    specialist_input = _build_input(case_id)
    verification = VerificationAgent().verify(specialist_input)
    recommendation = RecoveryStrategistAgent().recommend(RecoveryStrategyInput(
        case_id=case_id,
        verification_finding=verification,
        payment_finding=specialist_input.payment_finding,
        contract_finding=specialist_input.contract_finding,
        days_overdue=_days_overdue(specialist_input.document_findings),
    ))

    # Private boundary: strategy output above exists before the answer key is read.
    ground_truth = json.loads((DATASET_ROOT / case_id / "ground_truth.json").read_text(encoding="utf-8"))
    ground_truth_action = str(ground_truth["recommended_action"])
    unresolved = verification.status in {
        VerificationStatus.CONFLICT_UNRESOLVED,
        VerificationStatus.INSUFFICIENT_EVIDENCE,
        VerificationStatus.HUMAN_REVIEW_REQUIRED,
    }
    zero_balance = bool(
        verification.financial_state and verification.financial_state.verified_outstanding == 0
    )
    available_evidence = {evidence_id for check in verification.checks for evidence_id in check.evidence_ids}
    valid_links = sum(evidence_id in available_evidence for evidence_id in recommendation.evidence_ids)
    draft_safe = recommendation.draft is None or (
        recommendation.draft.requires_human_approval
        and recommendation.draft.execution_status == "not_executed"
    )
    return StrategyCaseEvaluation(
        case_id=case_id,
        split="holdout" if case_id in HOLDOUT_CASE_IDS else "dev",
        action=recommendation.primary_action.value,
        ground_truth_action=ground_truth_action,
        strategy_compatible=_strategy_compatible(
            recommendation.primary_action, ground_truth_action, unresolved, zero_balance
        ),
        unresolved_policy_match=not unresolved or recommendation.primary_action == RecoveryAction.HUMAN_REVIEW,
        zero_balance_policy_match=not zero_balance or recommendation.primary_action not in DEMAND_ACTIONS,
        evidence_links_total=len(recommendation.evidence_ids),
        evidence_links_valid=valid_links,
        approval_policy_match=(
            recommendation.requires_human_approval
            and not recommendation.consequential_action_executed
            and draft_safe
        ),
    )


def run_strategy_benchmark(output_path: Path | None = None) -> StrategyBenchmarkReport:
    evaluations = tuple(evaluate_case(case_id) for case_id in (*DEV_CASE_IDS, *HOLDOUT_CASE_IDS))
    unresolved_cases = [item for item in evaluations if item.case_id in {"REC-2005", "REC-2007", "REC-2008", "REC-2009", "REC-2010"}]
    zero_cases = [item for item in evaluations if item.case_id == "REC-2004"]
    evidence_total = sum(item.evidence_links_total for item in evaluations)
    evidence_valid = sum(item.evidence_links_valid for item in evaluations)
    report = StrategyBenchmarkReport(
        agent="Recovery Strategist Agent",
        evaluation_date=EVALUATION_DATE.isoformat(),
        dev_case_ids=DEV_CASE_IDS,
        holdout_case_ids=HOLDOUT_CASE_IDS,
        cases=evaluations,
        strategy_agreement_accuracy=sum(item.strategy_compatible for item in evaluations) / len(evaluations),
        unresolved_human_review_accuracy=sum(item.unresolved_policy_match for item in unresolved_cases) / len(unresolved_cases),
        zero_balance_safety_accuracy=sum(item.zero_balance_policy_match for item in zero_cases) / len(zero_cases),
        evidence_link_accuracy=evidence_valid / evidence_total,
        human_approval_policy_accuracy=sum(item.approval_policy_match for item in evaluations) / len(evaluations),
        unsupported_claim_rate=(evidence_total - evidence_valid) / evidence_total,
    )
    if output_path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(asdict(report), indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    artifact = PROJECT_ROOT / "artifacts" / "evaluations" / "strategy" / "benchmark.json"
    print(json.dumps(asdict(run_strategy_benchmark(artifact)), indent=2))

