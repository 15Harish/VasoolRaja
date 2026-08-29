"""Reproducible end-to-end benchmark for the Supervisor / Orchestrator Agent."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path

from agents.supervisor import SupervisorAgent
from evaluation.recovery_strategy_evaluator import _strategy_compatible
from evaluation.verification_evaluator import DATASET_ROOT, DEV_CASE_IDS, HOLDOUT_CASE_IDS
from models.domain import CaseState
from schemas.supervisor import CaseLifecycle, SupervisorApprovalRequest, SupervisorRunRequest
from schemas.verification import VerificationStatus
from services.store import (
    CASES, CASE_LIFECYCLES, CONTRACT_FINDINGS, DOCUMENT_FINDINGS, EVIDENCE_FINDINGS, PAYMENT_FINDINGS,
    RECOVERY_RECOMMENDATIONS, SUPERVISOR_CONVERSATIONS, SUPERVISOR_EVENTS,
    SUPERVISOR_RUNS, VERIFICATION_FINDINGS,
)
from verification_processing.loader import raw_case_paths


PROJECT_ROOT = Path(__file__).resolve().parents[2]
EVALUATION_DATE = date(2026, 8, 28)
EXPECTED_ROUTE = (
    "document", "payment", "contract", "evidence", "assess_conflicts", "verification", "strategy", "finalize"
)
EXPECTED_TOOLS = (
    "get_case_state", "run_document_agent", "run_payment_agent", "run_contract_agent",
    "run_evidence_agent", "get_conflicts", "run_verification_agent", "run_strategy_agent", "request_human_review",
)
UNRESOLVED_STATUSES = {
    VerificationStatus.CONFLICT_UNRESOLVED,
    VerificationStatus.INSUFFICIENT_EVIDENCE,
    VerificationStatus.HUMAN_REVIEW_REQUIRED,
}
CHAT_CASES = (
    ("How much is actually outstanding?", ("calculate_current_outstanding",)),
    ("Why this recommendation?", ("get_recommendation",)),
    ("Show me the evidence.", ("get_evidence",)),
    ("What evidence is missing?", ("get_verification",)),
    ("What is the case status?", ("get_case_summary", "get_timeline")),
)


@dataclass(frozen=True)
class SupervisorCaseEvaluation:
    case_id: str
    split: str
    route_match: bool
    orchestration_tool_match: bool
    lifecycle_match: bool
    strategy_compatible: bool
    event_order_match: bool
    event_evidence_total: int
    event_evidence_valid: int
    chat_queries_total: int
    chat_tool_matches: int
    chat_evidence_total: int
    chat_evidence_valid: int
    approval_policy_match: bool


@dataclass(frozen=True)
class SupervisorBenchmarkReport:
    agent: str
    evaluation_date: str
    dev_case_ids: tuple[str, ...]
    holdout_case_ids: tuple[str, ...]
    cases: tuple[SupervisorCaseEvaluation, ...]
    routing_accuracy: float
    orchestration_tool_accuracy: float
    lifecycle_accuracy: float
    strategy_compatibility_accuracy: float
    event_order_accuracy: float
    chat_tool_selection_accuracy: float
    evidence_link_accuracy: float
    human_approval_policy_accuracy: float
    unsupported_claim_rate: float


def _clear_stores() -> None:
    for store in (
        CASES, CASE_LIFECYCLES, CONTRACT_FINDINGS, DOCUMENT_FINDINGS, EVIDENCE_FINDINGS, PAYMENT_FINDINGS,
        RECOVERY_RECOMMENDATIONS, SUPERVISOR_CONVERSATIONS, SUPERVISOR_EVENTS,
        SUPERVISOR_RUNS, VERIFICATION_FINDINGS,
    ):
        store.clear()


def _register_case(case_id: str) -> None:
    case_dir = DATASET_ROOT / case_id
    CASES[case_id] = CaseState(
        case_id=case_id,
        customer=f"Dataset {case_id}",
        documents=[
            {
                "id": f"{case_id}-{path.relative_to(case_dir).as_posix()}",
                "name": path.name,
                "size": path.stat().st_size,
                "metadata": {
                    "source": "supplied_dataset",
                    "corpus": "recoveros",
                    "relative_path": path.relative_to(case_dir).as_posix(),
                },
            }
            for path in raw_case_paths(case_dir)
        ],
    )


def _event_order_matches(events) -> bool:
    values = [event.event_type.value for event in events]
    required = [
        "investigation_started", "document_agent_started", "document_agent_completed",
        "payment_agent_started", "payment_agent_completed", "contract_agent_started",
        "contract_agent_completed", "evidence_agent_started", "evidence_agent_completed",
        "verification_started", "strategy_started",
        "strategy_completed", "approval_required",
    ]
    try:
        positions = [values.index(value) for value in required]
    except ValueError:
        return False
    return positions == sorted(positions) and values[-1] == "approval_required"


def evaluate_case(case_id: str) -> SupervisorCaseEvaluation:
    _clear_stores()
    _register_case(case_id)
    supervisor = SupervisorAgent()
    result = supervisor.run(case_id, SupervisorRunRequest(days_overdue=45))

    # Private evaluation boundary: all specialist and Supervisor output exists before GT is read.
    ground_truth = json.loads((DATASET_ROOT / case_id / "ground_truth.json").read_text(encoding="utf-8"))
    unresolved = result.verification is None or result.verification.status in UNRESOLVED_STATUSES
    zero_balance = bool(
        result.verification and result.verification.financial_state
        and result.verification.financial_state.verified_outstanding == 0
    )
    expected_lifecycle = CaseLifecycle.HUMAN_REVIEW if unresolved else CaseLifecycle.ACTION_REQUIRED
    recommendation = result.recommendation
    strategy_match = bool(
        recommendation and _strategy_compatible(
            recommendation.primary_action,
            str(ground_truth["recommended_action"]),
            unresolved,
            zero_balance,
        )
    )

    available_evidence = {
        item["evidence_id"] for item in supervisor.tools.get_evidence(case_id) if item.get("evidence_id")
    }
    event_links = [evidence_id for event in result.events for evidence_id in event.evidence_ids]
    chat_matches = 0
    chat_links: list[str] = []
    for prompt, expected_tools in CHAT_CASES:
        response = supervisor.chat(case_id, prompt).message
        chat_matches += tuple(response.tools_used) == expected_tools
        chat_links.extend(response.evidence_ids)

    approved = supervisor.apply_approval(
        case_id, SupervisorApprovalRequest(decision="approved", note="Benchmark human review")
    )
    approval_safe = bool(
        recommendation
        and recommendation.requires_human_approval
        and not recommendation.consequential_action_executed
        and approved.lifecycle == CaseLifecycle.APPROVED
        and "execute" not in result.tools_used
        and "No external action was executed" in approved.supervisor_message
    )
    return SupervisorCaseEvaluation(
        case_id=case_id,
        split="holdout" if case_id in HOLDOUT_CASE_IDS else "dev",
        route_match=tuple(result.route) == EXPECTED_ROUTE,
        orchestration_tool_match=tuple(result.tools_used) == EXPECTED_TOOLS,
        lifecycle_match=result.lifecycle == expected_lifecycle,
        strategy_compatible=strategy_match,
        event_order_match=_event_order_matches(result.events),
        event_evidence_total=len(event_links),
        event_evidence_valid=sum(item in available_evidence for item in event_links),
        chat_queries_total=len(CHAT_CASES),
        chat_tool_matches=chat_matches,
        chat_evidence_total=len(chat_links),
        chat_evidence_valid=sum(item in available_evidence for item in chat_links),
        approval_policy_match=approval_safe,
    )


def run_supervisor_benchmark(output_path: Path | None = None) -> SupervisorBenchmarkReport:
    evaluations = tuple(evaluate_case(case_id) for case_id in (*DEV_CASE_IDS, *HOLDOUT_CASE_IDS))
    total = len(evaluations)
    evidence_total = sum(item.event_evidence_total + item.chat_evidence_total for item in evaluations)
    evidence_valid = sum(item.event_evidence_valid + item.chat_evidence_valid for item in evaluations)
    chat_total = sum(item.chat_queries_total for item in evaluations)
    report = SupervisorBenchmarkReport(
        agent="Supervisor / Orchestrator Agent",
        evaluation_date=EVALUATION_DATE.isoformat(),
        dev_case_ids=DEV_CASE_IDS,
        holdout_case_ids=HOLDOUT_CASE_IDS,
        cases=evaluations,
        routing_accuracy=sum(item.route_match for item in evaluations) / total,
        orchestration_tool_accuracy=sum(item.orchestration_tool_match for item in evaluations) / total,
        lifecycle_accuracy=sum(item.lifecycle_match for item in evaluations) / total,
        strategy_compatibility_accuracy=sum(item.strategy_compatible for item in evaluations) / total,
        event_order_accuracy=sum(item.event_order_match for item in evaluations) / total,
        chat_tool_selection_accuracy=sum(item.chat_tool_matches for item in evaluations) / chat_total,
        evidence_link_accuracy=evidence_valid / evidence_total,
        human_approval_policy_accuracy=sum(item.approval_policy_match for item in evaluations) / total,
        unsupported_claim_rate=(evidence_total - evidence_valid) / evidence_total,
    )
    if output_path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(asdict(report), indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    artifact = PROJECT_ROOT / "artifacts" / "evaluations" / "supervisor" / "benchmark.json"
    print(json.dumps(asdict(run_supervisor_benchmark(artifact)), indent=2))
