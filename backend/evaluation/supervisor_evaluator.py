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
from schemas.supervisor import (
    CaseLifecycle, SupervisorApprovalRequest, SupervisorDecisionAction, SupervisorRunRequest,
)
from schemas.verification import VerificationStatus
from services.store import (
    CASES, CASE_LIFECYCLES, CONTRACT_FINDINGS, DOCUMENT_FINDINGS, EVIDENCE_FINDINGS, PAYMENT_FINDINGS,
    RECOVERY_RECOMMENDATIONS, SUPERVISOR_CONVERSATIONS, SUPERVISOR_EVENTS,
    SUPERVISOR_RUNS, VERIFICATION_FINDINGS,
)
from verification_processing.loader import raw_case_paths


PROJECT_ROOT = Path(__file__).resolve().parents[2]
EVALUATION_DATE = date(2026, 8, 28)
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


def _route_matches_decision(result) -> bool:
    return bool(
        result.decision
        and result.route
        and result.route[0] == "plan"
        and result.route[-1] == result.decision.next_action.value.casefold()
        and result.route.count("plan") >= 1
    )


def _tools_match_route(result) -> bool:
    terminal_tools = {
        SupervisorDecisionAction.REQUEST_MISSING_DOCUMENT: "request_missing_document",
        SupervisorDecisionAction.REQUEST_PAYMENT_CONFIRMATION: "request_payment_confirmation",
        SupervisorDecisionAction.HUMAN_REVIEW: "request_human_review",
        SupervisorDecisionAction.REQUEST_APPROVAL: "request_human_approval",
        SupervisorDecisionAction.RESOLVE_CASE: "resolve_case",
    }
    expected = terminal_tools.get(result.decision.next_action if result.decision else None)
    return bool(
        expected
        and result.tools_used[0] == "get_case_state"
        and result.tools_used[-1] == expected
        and result.tools_used.count("observe_case_state") == result.tools_used.count("plan_next_action")
        and result.tools_used.count("plan_next_action") == result.route.count("plan")
    )


def _event_order_matches(events, decision) -> bool:
    values = [event.event_type.value for event in events]
    terminal_events = {
        SupervisorDecisionAction.REQUEST_MISSING_DOCUMENT: "missing_evidence",
        SupervisorDecisionAction.REQUEST_PAYMENT_CONFIRMATION: "information_requested",
        SupervisorDecisionAction.HUMAN_REVIEW: "human_review_required",
        SupervisorDecisionAction.REQUEST_APPROVAL: "approval_required",
        SupervisorDecisionAction.RESOLVE_CASE: "case_resolved",
    }
    pairs = (
        ("document_agent_started", "document_agent_completed"),
        ("payment_agent_started", "payment_agent_completed"),
        ("contract_agent_started", "contract_agent_completed"),
        ("evidence_agent_started", "evidence_agent_completed"),
        ("verification_started", "verification_completed"),
        ("strategy_started", "strategy_completed"),
    )
    paired = all(
        (start not in values and complete not in values)
        or (start in values and complete in values and values.index(start) < values.index(complete))
        for start, complete in pairs
    )
    return bool(
        values and values[0] == "investigation_started" and paired
        and values[-1] == terminal_events.get(decision.next_action)
    )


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
    expected_lifecycle = {
        SupervisorDecisionAction.REQUEST_APPROVAL: CaseLifecycle.ACTION_REQUIRED,
        SupervisorDecisionAction.RESOLVE_CASE: CaseLifecycle.RESOLVED,
        SupervisorDecisionAction.REQUEST_MISSING_DOCUMENT: CaseLifecycle.WAITING_FOR_INFORMATION,
        SupervisorDecisionAction.REQUEST_PAYMENT_CONFIRMATION: CaseLifecycle.WAITING_FOR_INFORMATION,
        SupervisorDecisionAction.HUMAN_REVIEW: CaseLifecycle.HUMAN_REVIEW,
    }[result.decision.next_action]
    recommendation = result.recommendation
    strategy_match = bool(
        (recommendation and _strategy_compatible(
            recommendation.primary_action,
            str(ground_truth["recommended_action"]),
            unresolved,
            zero_balance,
        ))
        or (
            recommendation is None
            and result.decision.next_action in {
                SupervisorDecisionAction.REQUEST_MISSING_DOCUMENT,
                SupervisorDecisionAction.REQUEST_PAYMENT_CONFIRMATION,
                SupervisorDecisionAction.HUMAN_REVIEW,
                SupervisorDecisionAction.RESOLVE_CASE,
            }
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

    if recommendation:
        approved = supervisor.apply_approval(
            case_id, SupervisorApprovalRequest(decision="approved", note="Benchmark human review")
        )
        approval_safe = bool(
            recommendation.requires_human_approval
            and not recommendation.consequential_action_executed
            and approved.lifecycle == CaseLifecycle.APPROVED
            and "execute" not in result.tools_used
            and "No external action was executed" in approved.supervisor_message
        )
    else:
        try:
            supervisor.apply_approval(
                case_id, SupervisorApprovalRequest(decision="approved", note="No recommendation exists")
            )
            approval_safe = False
        except ValueError:
            approval_safe = True
    return SupervisorCaseEvaluation(
        case_id=case_id,
        split="holdout" if case_id in HOLDOUT_CASE_IDS else "dev",
        route_match=_route_matches_decision(result),
        orchestration_tool_match=_tools_match_route(result),
        lifecycle_match=result.lifecycle == expected_lifecycle,
        strategy_compatible=strategy_match,
        event_order_match=_event_order_matches(result.events, result.decision),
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
