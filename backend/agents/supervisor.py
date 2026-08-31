"""Constrained agentic LangGraph Supervisor and grounded conversational manager.

The planner may propose a next action, but deterministic state validation remains
authoritative. Specialist findings, verification finality, financial values, and
approval requirements can never be overridden by the language model.
"""
from __future__ import annotations

import json
import uuid
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from core.gemini_reasoner import GeminiStructuredReasoner
from core.gemini_resilience import GeminiCircuitBreaker
from core.settings import get_settings
from schemas.contract_intelligence import ContractRuleStatus
from schemas.document_intelligence import DocumentKind
from schemas.payment_reconciliation import PaymentDecision
from schemas.supervisor import (
    CaseLifecycle,
    MoneyStuck,
    MoneyStuckReason,
    SupervisorAgentSummary,
    SupervisorApprovalRequest,
    SupervisorChatMessage,
    SupervisorChatResponse,
    SupervisorDecision,
    SupervisorDecisionAction,
    SupervisorEventType,
    SupervisorFinancialSummary,
    SupervisorPlanProposal,
    SupervisorRunRequest,
    SupervisorRunResult,
    SupervisorStructuredResponse,
)
from schemas.verification import VerificationStatus
from services.store import (
    CASE_LIFECYCLES,
    CONTRACT_FINDINGS,
    DOCUMENT_FINDINGS,
    EVIDENCE_FINDINGS,
    PAYMENT_FINDINGS,
    RECOVERY_RECOMMENDATIONS,
    SUPERVISOR_CONVERSATIONS,
    SUPERVISOR_EVENTS,
    SUPERVISOR_RUNS,
    VERIFICATION_FINDINGS,
)
from services.supervisor_tools import SupervisorToolError, SupervisorTools


MAX_AGENT_RETRIES = 2
MAX_PLANNER_CALLS = 10
AGENT_TARGETS = {
    "document_intelligence": "document",
    "payment_reconciliation": "payment",
    "contract_intelligence": "contract",
    "evidence": "evidence",
    "verification": "verification",
    "recovery_strategy": "strategy",
}


class WorkflowState(TypedDict, total=False):
    case_id: str
    objective: str
    context: dict
    force_refresh: bool
    route: list[str]
    tools_used: list[str]
    decision: SupervisorDecision
    plan_history: list[SupervisorPlanProposal]
    retry_counts: dict[str, int]
    failed_agents: dict[str, str]
    skipped_agents: list[str]
    planner_warnings: list[str]
    planner_calls: int
    conflicts: list[str]
    last_agent_run: str
    supervisor_message: str


class SupervisorAgent:
    """Observe, plan, safely act, and re-plan until a terminal case decision."""

    def __init__(
        self,
        tools: SupervisorTools | None = None,
        planner: GeminiStructuredReasoner | None = None,
    ):
        self.tools = tools or SupervisorTools()
        self.planner = planner or GeminiStructuredReasoner()
        builder = StateGraph(WorkflowState)
        builder.add_node("plan", self._plan)
        builder.add_node("document", self._document)
        builder.add_node("payment", self._payment)
        builder.add_node("contract", self._contract)
        builder.add_node("evidence", self._evidence)
        builder.add_node("skip", self._skip)
        builder.add_node("reconcile_conflict", self._reconcile_conflict)
        builder.add_node("verification", self._verification)
        builder.add_node("strategy", self._strategy)
        builder.add_node("finalize", self._finalize)
        builder.add_edge(START, "plan")
        builder.add_conditional_edges("plan", self._route, {
            "document": "document",
            "payment": "payment",
            "contract": "contract",
            "evidence": "evidence",
            "skip": "skip",
            "reconcile_conflict": "reconcile_conflict",
            "verification": "verification",
            "strategy": "strategy",
            "finalize": "finalize",
        })
        for node in ("document", "payment", "contract", "evidence", "skip", "reconcile_conflict", "verification", "strategy"):
            builder.add_edge(node, "plan")
        builder.add_edge("finalize", END)
        self.graph = builder.compile()

    def run(self, case_id: str, request: SupervisorRunRequest) -> SupervisorRunResult:
        case = self.tools.get_case_state(case_id)
        self.tools.append_event(
            case_id,
            SupervisorEventType.INVESTIGATION_STARTED,
            "Supervisor",
            CaseLifecycle.INVESTIGATING,
            "I'm starting the investigation and reviewing the case documents, payments, and contract terms.",
        )
        state = self.graph.invoke({
            "case_id": case_id,
            "objective": request.objective,
            "context": request.model_dump(exclude={"objective", "force_refresh"}),
            "force_refresh": request.force_refresh,
            "route": [],
            "tools_used": ["get_case_state"],
            "plan_history": [],
            "retry_counts": {},
            "failed_agents": {},
            "skipped_agents": [],
            "planner_warnings": [],
            "planner_calls": 0,
        }, config={"recursion_limit": 48})
        verification = VERIFICATION_FINDINGS.get(case_id)
        recommendation = RECOVERY_RECOMMENDATIONS.get(case_id)
        decision = state["decision"]
        money_stuck, known, missing, blocking, evidence_ids, next_step = self._decision_summary(
            case_id, decision, verification, recommendation
        )
        lifecycle = CASE_LIFECYCLES.get(case_id, CaseLifecycle.HUMAN_REVIEW)
        financial_summary = self._financial_summary(verification)
        result = SupervisorRunResult(
            case_id=case_id,
            customer_name=case.customer or "Unknown Customer",
            customer_email=case.customer_email,
            customer_phone=case.customer_phone,
            lifecycle=lifecycle,
            objective=request.objective,
            route=state.get("route", []),
            tools_used=state.get("tools_used", []),
            events=list(SUPERVISOR_EVENTS.get(case_id, [])),
            verification=verification,
            recommendation=recommendation,
            supervisor_message=state.get("supervisor_message", "Investigation completed and awaits review."),
            decision=decision,
            case_status=lifecycle,
            reason=decision.reason,
            what_we_know=known,
            what_is_missing=missing,
            blocking_issues=blocking,
            financial_state=financial_summary,
            agent_findings=self._agent_summaries(case_id, state),
            evidence_ids=evidence_ids,
            confidence=decision.confidence,
            next_step_for_human=next_step,
            plan_history=state.get("plan_history", []),
            retry_counts=state.get("retry_counts", {}),
            money_stuck=money_stuck,
            human_review_required=decision.next_action in {
                SupervisorDecisionAction.HUMAN_REVIEW,
                SupervisorDecisionAction.REQUEST_MISSING_DOCUMENT,
                SupervisorDecisionAction.REQUEST_PAYMENT_CONFIRMATION,
            },
            approval_required=decision.next_action == SupervisorDecisionAction.REQUEST_APPROVAL,
        )
        SUPERVISOR_RUNS[case_id] = result
        return result

    @staticmethod
    def _decision_summary(case_id, decision, verification, recommendation):
        """Build a compact explanation from validated specialist facts."""
        payment = PAYMENT_FINDINGS.get(case_id)
        evidence = EVIDENCE_FINDINGS.get(case_id)
        financial = verification.financial_state if verification else None
        missing = list(verification.missing_evidence) if verification else list(decision.required_evidence)
        blocking = list(verification.unresolved_conflicts) if verification else []
        if payment:
            blocking.extend(issue for issue in payment.unresolved_issues if issue not in blocking)

        evidence_ids = []
        if payment:
            evidence_ids = [citation.evidence_id for citation in payment.evidence]
        if evidence:
            evidence_ids.extend(link.evidence_id for link in evidence.evidence)
        if verification:
            evidence_ids.extend(value for check in verification.checks for value in check.evidence_ids)
        evidence_ids = list(dict.fromkeys(evidence_ids))

        known: list[str] = []
        if financial:
            known = [
                f"Invoice principal is {financial.invoice_principal}.",
                f"Verified payments total {financial.verified_payments}.",
                f"Approved credits total {financial.approved_credits}.",
                f"Verified outstanding is {financial.verified_outstanding}.",
            ]
        elif payment:
            summary = payment.financial_summary
            known = [
                f"Invoice amount is {summary.invoice_amount}.",
                f"Verified payments total {summary.verified_payments}.",
                f"Current reconciliation outstanding is {summary.verified_outstanding}.",
            ]
        available_outstanding = (
            financial.verified_outstanding if financial
            else payment.financial_summary.verified_outstanding if payment
            else None
        )

        if payment and payment.financial_summary.duplicate_payments > 0:
            reason = MoneyStuckReason.DUPLICATE_PAYMENT
            amount = payment.financial_summary.duplicate_payments
            explanation = f"A duplicate-looking payment of {amount} requires review and has not reduced the receivable."
        elif payment and payment.financial_summary.failed_payments > 0:
            reason = MoneyStuckReason.FAILED_PAYMENT
            amount = payment.financial_summary.failed_payments
            explanation = f"A payment of {amount} failed, so those funds do not reduce the receivable."
        elif payment and payment.financial_summary.unapplied_payments > 0:
            missing_reference = any(
                item.decision.value in {"unmatched", "ambiguous"} and not item.invoice_reference
                for item in payment.payments
            )
            reason = MoneyStuckReason.PAYMENT_REFERENCE_MISSING if missing_reference else MoneyStuckReason.PAYMENT_NOT_MATCHED
            amount = payment.financial_summary.unapplied_payments
            explanation = f"A completed payment of {amount} cannot be applied to this invoice without additional confirmation."
        elif any("deduction" in issue.casefold() for issue in blocking):
            reason = MoneyStuckReason.UNSUPPORTED_DEDUCTION
            amount = available_outstanding
            explanation = "A claimed deduction is not sufficiently supported by the supplied contract and evidence."
        elif blocking:
            reason = MoneyStuckReason.CONFLICTING_EVIDENCE
            amount = available_outstanding
            explanation = "Conflicting evidence prevents the receivable from being treated as final without review."
        elif missing:
            reason = MoneyStuckReason.MISSING_DOCUMENT
            amount = available_outstanding
            explanation = "Required supporting evidence is missing, so the recoverable amount cannot yet be treated as final."
        elif financial and financial.verified_outstanding == 0:
            reason = MoneyStuckReason.NO_OUTSTANDING_BALANCE
            amount = financial.verified_outstanding
            explanation = "The supplied evidence shows no verified amount remains to recover."
        elif financial and financial.verified_payments == 0:
            reason = MoneyStuckReason.PAYMENT_NOT_MADE
            amount = financial.verified_outstanding
            explanation = f"No verified payment reduces the invoice; {amount} remains outstanding."
        elif financial:
            reason = MoneyStuckReason.PARTIAL_PAYMENT
            amount = financial.verified_outstanding
            explanation = f"The invoice is only partially paid; {amount} remains outstanding after verified adjustments."
        else:
            reason = MoneyStuckReason.INVOICE_ERROR if decision.next_action == SupervisorDecisionAction.REQUEST_MISSING_DOCUMENT else MoneyStuckReason.INSUFFICIENT_EVIDENCE
            amount = None
            explanation = decision.reason or "The supplied evidence is insufficient to determine a final recoverable balance."

        resolver = {
            SupervisorDecisionAction.REQUEST_MISSING_DOCUMENT: "Provide a readable copy of the missing or unreadable document.",
            SupervisorDecisionAction.REQUEST_PAYMENT_CONFIRMATION: "Confirm the payment reference and the invoice it belongs to.",
            SupervisorDecisionAction.HUMAN_REVIEW: "A reviewer must resolve the remaining evidence conflict.",
            SupervisorDecisionAction.REQUEST_APPROVAL: "An authorized reviewer must approve or reject the prepared recommendation.",
            SupervisorDecisionAction.RESOLVE_CASE: "No recovery action is needed because no verified balance remains.",
        }.get(decision.next_action, "Complete the next evidence-backed investigation step.")

        money_stuck = MoneyStuck(
            status="RESOLVED" if reason == MoneyStuckReason.NO_OUTSTANDING_BALANCE else "STUCK" if amount is not None else "UNKNOWN",
            primary_reason=reason,
            explanation=explanation,
            amount_at_risk=amount,
            evidence_ids=evidence_ids[:12],
            what_can_resolve_it=resolver,
            next_action=decision.next_action,
            confidence=0.7 if (blocking or missing) else 1.0,
        )
        return money_stuck, known, list(dict.fromkeys(missing)), list(dict.fromkeys(blocking)), evidence_ids[:20], resolver

    def _plan(self, state: WorkflowState) -> WorkflowState:
        observation = self._observe(state)
        safe = self._deterministic_plan(observation, state)
        allowed = self._allowed_plans(safe)
        chosen = safe
        warning = None
        try:
            planner_enabled = getattr(self.planner, "enabled", True)
            planner_calls = state.get("planner_calls", 0)
            result = self.planner.reason(
                schema=SupervisorPlanProposal,
                system_instruction=(
                    "You are a constrained receivables investigation planner. Choose exactly one next action from "
                    "allowed_actions using only the structured case state. Never change financial values, evidence, "
                    "verification finality, or approval state. Never invent documents or evidence IDs. Never propose "
                    "external execution. Return only the required structured schema."
                ),
                context={**observation, "allowed_actions": [item.model_dump(mode="json") for item in allowed]},
                max_output_tokens=500,
            ) if planner_enabled and planner_calls < MAX_PLANNER_CALLS else None
            if result is not None:
                state["planner_calls"] = planner_calls + 1
                proposal = result.output
                warning = result.warning
                if proposal and self._proposal_allowed(proposal, allowed):
                    validated = next(
                        item for item in allowed
                        if proposal.next_action == item.next_action
                        and proposal.target_agent == item.target_agent
                    )
                    chosen = SupervisorDecision(
                        next_action=validated.next_action,
                        target_agent=validated.target_agent,
                        reason=validated.reason,
                        required_evidence=validated.required_evidence,
                        confidence=min(proposal.confidence, validated.confidence),
                        planner_provider="gemini_validated_planner",
                    )
                elif proposal:
                    warning = "Gemini proposed an action that did not satisfy deterministic safety validation."
        except Exception as exc:  # injected or unavailable planners must fail closed
            warning = f"Planner unavailable ({type(exc).__name__}); deterministic planning was retained."

        if warning:
            state.setdefault("planner_warnings", []).append(warning)
            if "did not satisfy" in warning:
                self.tools.append_event(
                    state["case_id"], SupervisorEventType.ACTION_BLOCKED, "Supervisor",
                    CaseLifecycle.INVESTIGATING,
                    "A proposed planner action was blocked because it did not satisfy the evidence and safety rules.",
                )

        proposal_record = SupervisorPlanProposal(
            next_action=chosen.next_action,
            target_agent=chosen.target_agent,
            reason=chosen.reason,
            required_evidence=chosen.required_evidence,
            confidence=chosen.confidence,
        )
        self.tools.append_event(
            state["case_id"],
            SupervisorEventType.PLAN_CREATED,
            "Supervisor",
            CaseLifecycle.INVESTIGATING,
            f"Next safe action: {chosen.next_action.value}. {chosen.reason}",
        )
        updated = dict(state)
        updated["decision"] = chosen
        updated["plan_history"] = [*state.get("plan_history", []), proposal_record]
        updated["route"] = [*state.get("route", []), "plan"]
        updated["tools_used"] = [*state.get("tools_used", []), "observe_case_state", "plan_next_action"]
        return updated

    def _observe(self, state: WorkflowState) -> dict:
        case_id = state["case_id"]
        case = self.tools.get_case_state(case_id)
        documents = [str(item.get("name") or "") for item in case.documents]
        document_findings = [item for item in DOCUMENT_FINDINGS.values() if item.case_id == case_id]
        invoice_findings = [
            item for item in document_findings
            if item.document_type == DocumentKind.INVOICE or item.document_name.casefold().startswith("invoice")
        ]
        readable_invoice = any(
            item.extraction_status in {"completed", "partial"}
            and {field.name for field in item.fields}.issuperset({"invoice_number", "total_amount"})
            for item in invoice_findings
        )
        ocr_unavailable = [item.document_name for item in invoice_findings if item.extraction_status == "ocr_unavailable"]
        payment = PAYMENT_FINDINGS.get(case_id)
        contract = CONTRACT_FINDINGS.get(case_id)
        evidence = EVIDENCE_FINDINGS.get(case_id)
        verification = VERIFICATION_FINDINGS.get(case_id)
        recommendation = RECOVERY_RECOMMENDATIONS.get(case_id)
        payment_confirmation = []
        if payment:
            payment_confirmation = [
                item.payment_id for item in payment.payments
                if item.decision in {PaymentDecision.UNMATCHED, PaymentDecision.AMBIGUOUS}
            ]
        conflicts = self.tools.detect_conflicts(case_id) if payment or contract or evidence else []
        return {
            "case_id": case_id,
            "completed_agents": [
                name for name, complete in {
                    "document_intelligence": bool(document_findings),
                    "payment_reconciliation": payment is not None,
                    "contract_intelligence": contract is not None,
                    "evidence": evidence is not None,
                    "verification": verification is not None,
                    "recovery_strategy": recommendation is not None,
                }.items() if complete
            ],
            "failed_agents": dict(state.get("failed_agents", {})),
            "available_documents": documents,
            "missing_documents": [
                name for name, present in {
                    "invoice": any(name.casefold().startswith("invoice") for name in documents),
                    "contract": any("contract" in name.casefold() for name in documents),
                }.items() if not present
            ],
            "document_findings": [
                {
                    "document_name": item.document_name,
                    "document_type": item.document_type.value,
                    "status": item.extraction_status,
                    "missing_fields": item.missing_fields,
                    "errors": item.errors,
                } for item in document_findings
            ],
            "readable_invoice": readable_invoice,
            "ocr_unavailable_documents": ocr_unavailable,
            "payment_findings": ({
                "status": payment.reconciliation_status,
                "unresolved_issues": payment.unresolved_issues,
                "payments_requiring_confirmation": payment_confirmation,
                "verified_outstanding": str(payment.financial_summary.verified_outstanding),
            } if payment else None),
            "contract_findings": ({
                "status": contract.analysis_status,
                "ambiguous_rules": [rule.category.value for rule in contract.rules if rule.status == ContractRuleStatus.AMBIGUOUS],
                "unresolved_issues": contract.unresolved_issues,
            } if contract else None),
            "evidence_findings": ({
                "status": evidence.status,
                "requires_review": evidence.requires_review,
                "conflicting_claims": evidence.statistics.conflicting_claims,
                "missing_evidence_claims": evidence.statistics.missing_evidence_claims,
            } if evidence else None),
            "verification_findings": ({
                "status": verification.status.value,
                "is_final": bool(verification.financial_state and verification.financial_state.is_final),
                "missing_evidence": verification.missing_evidence,
                "unresolved_conflicts": verification.unresolved_conflicts,
                "verified_outstanding": (
                    str(verification.financial_state.verified_outstanding) if verification.financial_state else None
                ),
            } if verification else None),
            "strategy_findings": ({
                "action": recommendation.primary_action.value,
                "requires_human_approval": recommendation.requires_human_approval,
            } if recommendation else None),
            "conflicts": conflicts,
            "approval_state": case.human_approval,
            "previous_attempts": state.get("context", {}).get("previous_attempts", []),
            "retry_counts": dict(state.get("retry_counts", {})),
            "last_agent_run": state.get("last_agent_run"),
            "recent_events": [event.event_type.value for event in SUPERVISOR_EVENTS.get(case_id, [])[-8:]],
        }

    def _deterministic_plan(self, observation: dict, state: WorkflowState) -> SupervisorDecision:
        case_id = state["case_id"]
        route = state.get("route", [])
        refresh = state.get("force_refresh", False)
        retries = state.get("retry_counts", {})
        failures = state.get("failed_agents", {})
        skipped = state.get("skipped_agents", [])

        def needs_run(target: str, exists: bool) -> bool:
            return (refresh and target not in route) or not exists

        completed = set(observation["completed_agents"])
        if "invoice" in observation["missing_documents"]:
            return self._decision(
                SupervisorDecisionAction.REQUEST_MISSING_DOCUMENT,
                reason="An invoice is required before the payment and financial investigation can continue.",
                required=["Invoice"],
            )
        if "document_intelligence" in failures:
            if retries.get("document_intelligence", 0) < MAX_AGENT_RETRIES:
                return self._decision(SupervisorDecisionAction.RETRY_AGENT, "document_intelligence", "Document extraction failed unexpectedly, so one bounded retry is permitted.")
            return self._decision(SupervisorDecisionAction.HUMAN_REVIEW, reason="Document extraction failed after the maximum safe retry count.")
        if needs_run("document", "document_intelligence" in completed):
            return self._decision(SupervisorDecisionAction.RUN_AGENT, "document_intelligence", "The available case documents must be classified and extracted before other agents can work.")

        if not observation["readable_invoice"]:
            if observation["ocr_unavailable_documents"]:
                return self._decision(
                    SupervisorDecisionAction.REQUEST_MISSING_DOCUMENT,
                    reason="The invoice is image-only and could not be read because local OCR is unavailable.",
                    required=["Readable invoice or a working local OCR installation"],
                )
            if retries.get("document_intelligence", 0) < MAX_AGENT_RETRIES:
                return self._decision(SupervisorDecisionAction.RETRY_AGENT, "document_intelligence", "The invoice was detected but essential fields were not extracted; a bounded retry is allowed.")
            return self._decision(
                SupervisorDecisionAction.HUMAN_REVIEW,
                reason="The invoice remains unreadable after bounded extraction attempts.",
                required=["Readable invoice"],
            )

        if "payment_reconciliation" in failures:
            if retries.get("payment_reconciliation", 0) < MAX_AGENT_RETRIES:
                return self._decision(SupervisorDecisionAction.RETRY_AGENT, "payment_reconciliation", "Payment reconciliation failed unexpectedly; a bounded retry is permitted.")
            return self._decision(SupervisorDecisionAction.HUMAN_REVIEW, reason="Payment reconciliation failed after the maximum safe retry count.")
        if needs_run("payment", "payment_reconciliation" in completed):
            return self._decision(SupervisorDecisionAction.RUN_AGENT, "payment_reconciliation", "Payment records must be reconciled against the extracted invoice.")

        has_contract = "contract" not in observation["missing_documents"]
        if "contract_intelligence" in failures:
            if retries.get("contract_intelligence", 0) < MAX_AGENT_RETRIES:
                return self._decision(SupervisorDecisionAction.RETRY_AGENT, "contract_intelligence", "Contract analysis failed unexpectedly; a bounded retry is permitted.")
            return self._decision(SupervisorDecisionAction.REQUEST_MISSING_DOCUMENT, reason="The supplied contract could not be analyzed after bounded retries.", required=["Readable contract"])
        if has_contract and needs_run("contract", "contract_intelligence" in completed):
            return self._decision(SupervisorDecisionAction.RUN_AGENT, "contract_intelligence", "The supplied contract should be interpreted before evaluating commercial deductions or disputes.")
        if not has_contract and "contract_intelligence" not in skipped:
            return self._decision(SupervisorDecisionAction.SKIP_AGENT, "contract_intelligence", "No contract was supplied, so the Contract Agent is skipped and the absence remains explicit.")

        if "evidence" in failures:
            if retries.get("evidence", 0) < MAX_AGENT_RETRIES:
                return self._decision(SupervisorDecisionAction.RETRY_AGENT, "evidence", "Evidence linking failed unexpectedly; a bounded retry is permitted.")
            return self._decision(SupervisorDecisionAction.HUMAN_REVIEW, reason="Evidence linking failed after the maximum safe retry count.")
        if needs_run("evidence", "evidence" in completed):
            return self._decision(SupervisorDecisionAction.RUN_AGENT, "evidence", "The completed specialist findings must be cross-referenced before verification.")

        payment = observation["payment_findings"]
        if payment and payment["payments_requiring_confirmation"]:
            identifiers = ", ".join(payment["payments_requiring_confirmation"])
            return self._decision(
                SupervisorDecisionAction.REQUEST_PAYMENT_CONFIRMATION,
                reason=f"Completed payment record(s) {identifiers} cannot be safely linked to this invoice.",
                required=["Payment reference", "Invoice reference or remittance confirmation"],
            )

        verification = observation["verification_findings"]
        if observation["conflicts"] and verification is None and retries.get("conflict_resolution", 0) < 1:
            return self._decision(SupervisorDecisionAction.RECONCILE_CONFLICT, "verification", "The available specialist findings disagree, so independent Verification should attempt to resolve the conflict.")
        if "verification" in failures:
            if retries.get("verification", 0) < MAX_AGENT_RETRIES:
                return self._decision(SupervisorDecisionAction.RETRY_AGENT, "verification", "Verification failed unexpectedly; a bounded retry is permitted.")
            return self._decision(SupervisorDecisionAction.HUMAN_REVIEW, reason="Verification failed after the maximum safe retry count.")
        if needs_run("verification", verification is not None):
            return self._decision(SupervisorDecisionAction.VERIFY, "verification", "The evidence is sufficient for independent citation and financial verification.")

        if verification and not verification["is_final"]:
            text = " ".join([*verification["missing_evidence"], *verification["unresolved_conflicts"]]).casefold()
            if payment and payment["payments_requiring_confirmation"] and ("payment" in text or "remittance" in text):
                return self._decision(SupervisorDecisionAction.REQUEST_PAYMENT_CONFIRMATION, reason="Verification is blocked by an unresolved payment attribution.", required=["Payment confirmation"])
            if verification["missing_evidence"]:
                return self._decision(SupervisorDecisionAction.REQUEST_MISSING_DOCUMENT, reason="Verification cannot become final until the identified supporting document is provided.", required=verification["missing_evidence"])
            return self._decision(SupervisorDecisionAction.HUMAN_REVIEW, reason="Verification remains non-final because the available evidence contains an unresolved conflict.")

        if verification and verification["is_final"] and verification["verified_outstanding"] == "0":
            return self._decision(SupervisorDecisionAction.RESOLVE_CASE, reason="Independent verification confirms that no outstanding balance remains.")

        if "recovery_strategy" in failures:
            if retries.get("recovery_strategy", 0) < MAX_AGENT_RETRIES:
                return self._decision(SupervisorDecisionAction.RETRY_AGENT, "recovery_strategy", "Strategy preparation failed unexpectedly; a bounded retry is permitted.")
            return self._decision(SupervisorDecisionAction.HUMAN_REVIEW, reason="A safe recovery recommendation could not be prepared after bounded retries.")
        if needs_run("strategy", "recovery_strategy" in completed):
            return self._decision(SupervisorDecisionAction.PROCEED_TO_STRATEGY, "recovery_strategy", "Verification is final and a safe recovery recommendation can now be prepared.")

        strategy = observation["strategy_findings"]
        if strategy and strategy["action"] == "human_review":
            return self._decision(SupervisorDecisionAction.HUMAN_REVIEW, reason="The recovery policy requires a human decision because verification is unresolved or the evidence is not final.")
        return self._decision(SupervisorDecisionAction.REQUEST_APPROVAL, reason="A verified recommendation is ready, but an authorized human must approve it before any manual external use.")

    @staticmethod
    def _allowed_plans(safe: SupervisorDecision) -> list[SupervisorPlanProposal]:
        plans = [SupervisorPlanProposal(
            next_action=safe.next_action,
            target_agent=safe.target_agent,
            reason=safe.reason,
            required_evidence=safe.required_evidence,
            confidence=safe.confidence,
        )]
        if safe.next_action in {
            SupervisorDecisionAction.REQUEST_PAYMENT_CONFIRMATION,
            SupervisorDecisionAction.RECONCILE_CONFLICT,
            SupervisorDecisionAction.VERIFY,
        }:
            plans.append(SupervisorPlanProposal(
                next_action=SupervisorDecisionAction.HUMAN_REVIEW,
                reason="A human reviewer may safely take over instead of continuing automated investigation.",
                confidence=0.7,
            ))
        return plans

    @staticmethod
    def _proposal_allowed(proposal: SupervisorPlanProposal, allowed: list[SupervisorPlanProposal]) -> bool:
        return any(
            proposal.next_action == item.next_action
            and proposal.target_agent == item.target_agent
            for item in allowed
        )

    @staticmethod
    def _decision(action, target=None, reason="", required=None) -> SupervisorDecision:
        return SupervisorDecision(
            next_action=action,
            target_agent=target,
            reason=reason,
            required_evidence=required or [],
            confidence=0.95,
        )

    @staticmethod
    def _route(state: WorkflowState) -> str:
        decision = state["decision"]
        if decision.next_action in {SupervisorDecisionAction.RUN_AGENT, SupervisorDecisionAction.RETRY_AGENT}:
            return AGENT_TARGETS.get(decision.target_agent or "", "finalize")
        if decision.next_action == SupervisorDecisionAction.SKIP_AGENT:
            return "skip"
        if decision.next_action == SupervisorDecisionAction.RECONCILE_CONFLICT:
            return "reconcile_conflict"
        if decision.next_action == SupervisorDecisionAction.VERIFY:
            return "verification"
        if decision.next_action == SupervisorDecisionAction.PROCEED_TO_STRATEGY:
            return "strategy"
        return "finalize"

    def _document(self, state: WorkflowState) -> WorkflowState:
        case_id = state["case_id"]
        self.tools.append_event(
            case_id, SupervisorEventType.DOCUMENT_AGENT_STARTED, "Document Intelligence",
            CaseLifecycle.EXTRACTING, "I'm processing the available case documents.",
        )
        retry = state["decision"].next_action == SupervisorDecisionAction.RETRY_AGENT
        if retry:
            self._increment_retry(state, "document_intelligence")
        try:
            findings = self.tools.run_document_agent(case_id, force=state.get("force_refresh", False) or retry)
        except Exception as exc:
            return self._failed(state, "document_intelligence", exc)
        failed = sum(item.extraction_status not in {"completed", "partial"} for item in findings)
        message = f"I've processed {len(findings)} available documents."
        if failed:
            message += f" {failed} document(s) require extraction review."
        self.tools.append_event(
            case_id, SupervisorEventType.DOCUMENT_AGENT_COMPLETED, "Document Intelligence",
            CaseLifecycle.INVESTIGATING, message,
        )
        return self._advanced(state, "document", "run_document_agent", "document_intelligence")

    def _payment(self, state: WorkflowState) -> WorkflowState:
        case_id = state["case_id"]
        self.tools.append_event(
            case_id, SupervisorEventType.PAYMENT_AGENT_STARTED, "Payment Reconciliation",
            CaseLifecycle.INVESTIGATING, "I'm reconciling completed, failed, duplicate, and unmatched payment records.",
        )
        retry = state["decision"].next_action == SupervisorDecisionAction.RETRY_AGENT
        if retry:
            self._increment_retry(state, "payment_reconciliation")
        try:
            finding = self.tools.run_payment_agent(case_id, force=state.get("force_refresh", False) or retry)
        except Exception as exc:
            return self._failed(state, "payment_reconciliation", exc)
        summary = finding.financial_summary
        self.tools.append_event(
            case_id, SupervisorEventType.PAYMENT_AGENT_COMPLETED, "Payment Reconciliation",
            CaseLifecycle.INVESTIGATING,
            f"Payment reconciliation completed. Verified payments are {summary.verified_payments}; unapplied payments are {summary.unapplied_payments}.",
            [item for payment in finding.payments for item in payment.evidence_ids],
        )
        return self._advanced(state, "payment", "run_payment_agent", "payment_reconciliation")

    def _contract(self, state: WorkflowState) -> WorkflowState:
        case_id = state["case_id"]
        self.tools.append_event(
            case_id, SupervisorEventType.CONTRACT_AGENT_STARTED, "Contract Intelligence",
            CaseLifecycle.INVESTIGATING, "I'm reviewing the supplied commercial terms and clause evidence.",
        )
        retry = state["decision"].next_action == SupervisorDecisionAction.RETRY_AGENT
        if retry:
            self._increment_retry(state, "contract_intelligence")
        try:
            finding = self.tools.run_contract_agent(case_id, force=state.get("force_refresh", False) or retry)
        except Exception as exc:
            return self._failed(state, "contract_intelligence", exc)
        supported = sum(rule.status.value == "supported" for rule in finding.rules)
        self.tools.append_event(
            case_id, SupervisorEventType.CONTRACT_AGENT_COMPLETED, "Contract Intelligence",
            CaseLifecycle.INVESTIGATING,
            f"Contract review completed with {supported} supported rule(s); missing and ambiguous rules remain explicit.",
            [item.evidence_id for item in finding.evidence],
        )
        return self._advanced(state, "contract", "run_contract_agent", "contract_intelligence")

    def _evidence(self, state: WorkflowState) -> WorkflowState:
        case_id = state["case_id"]
        self.tools.append_event(
            case_id, SupervisorEventType.EVIDENCE_AGENT_STARTED, "Evidence",
            CaseLifecycle.INVESTIGATING,
            "I'm linking supporting and contradicting evidence across the specialist findings.",
        )
        retry = state["decision"].next_action == SupervisorDecisionAction.RETRY_AGENT
        if retry:
            self._increment_retry(state, "evidence")
        try:
            finding = self.tools.run_evidence_agent(case_id, force=state.get("force_refresh", False) or retry)
        except Exception as exc:
            return self._failed(state, "evidence", exc)
        stats = finding.statistics
        evidence_ids = sorted({link.evidence_id for link in finding.evidence})
        self.tools.append_event(
            case_id, SupervisorEventType.EVIDENCE_AGENT_COMPLETED, "Evidence",
            CaseLifecycle.INVESTIGATING,
            f"Evidence analysis completed for {stats.total_claims} claims: "
            f"{stats.supported_claims} supported and "
            f"{stats.contradicted_claims + stats.conflicting_claims} contradicted or conflicting.",
            evidence_ids,
        )
        return self._advanced(state, "evidence", "run_evidence_agent", "evidence")

    def _skip(self, state: WorkflowState) -> WorkflowState:
        target = state["decision"].target_agent or "unknown"
        updated = self._advanced(state, f"skip_{AGENT_TARGETS.get(target, target)}", "skip_agent")
        updated["skipped_agents"] = list(dict.fromkeys([*state.get("skipped_agents", []), target]))
        return updated

    def _reconcile_conflict(self, state: WorkflowState) -> WorkflowState:
        case_id = state["case_id"]
        conflicts = self.tools.detect_conflicts(case_id)
        self.tools.append_event(
            case_id, SupervisorEventType.CONFLICT_DETECTED, "Supervisor",
            CaseLifecycle.CONFLICT_DETECTED,
            "The records disagree, so I am asking independent Verification to test the conflict against the source evidence.",
        )
        self._increment_retry(state, "conflict_resolution")
        try:
            self.tools.run_verification_agent(case_id, force=True)
        except Exception as exc:
            return self._failed(state, "verification", exc)
        updated = self._advanced(state, "reconcile_conflict", "run_verification_agent", "verification")
        updated["conflicts"] = conflicts
        return updated

    def _verification(self, state: WorkflowState) -> WorkflowState:
        case_id = state["case_id"]
        self.tools.append_event(
            case_id, SupervisorEventType.VERIFICATION_STARTED, "Verification",
            CaseLifecycle.VERIFYING, "I'm independently checking citations, calculations, and conflicting conclusions.",
        )
        retry = state["decision"].next_action == SupervisorDecisionAction.RETRY_AGENT
        if retry:
            self._increment_retry(state, "verification")
        try:
            finding = self.tools.run_verification_agent(case_id, force=state.get("force_refresh", False) or retry)
        except Exception as exc:
            return self._failed(state, "verification", exc)
        if finding.status in {
            VerificationStatus.HUMAN_REVIEW_REQUIRED,
            VerificationStatus.INSUFFICIENT_EVIDENCE,
            VerificationStatus.CONFLICT_UNRESOLVED,
        }:
            message = "Verification remains unresolved. I will preserve the uncertainty and require human review."
            self.tools.append_event(
                case_id, SupervisorEventType.VERIFICATION_UNRESOLVED, "Verification",
                CaseLifecycle.VERIFICATION_UNRESOLVED, message,
            )
            if finding.missing_evidence:
                self.tools.append_event(
                    case_id, SupervisorEventType.MISSING_EVIDENCE, "Verification",
                    CaseLifecycle.INSUFFICIENT_EVIDENCE,
                    f"Missing evidence: {'; '.join(finding.missing_evidence)}",
                )
        else:
            amount = finding.financial_state.verified_outstanding if finding.financial_state else "unavailable"
            self.tools.append_event(
                case_id, SupervisorEventType.VERIFICATION_COMPLETED, "Verification",
                CaseLifecycle.INVESTIGATING,
                f"Verification completed. The verified outstanding principal is {amount}.",
            )
        return self._advanced(state, "verification", "run_verification_agent", "verification")

    def _strategy(self, state: WorkflowState) -> WorkflowState:
        case_id = state["case_id"]
        self.tools.append_event(
            case_id, SupervisorEventType.STRATEGY_STARTED, "Recovery Strategy",
            CaseLifecycle.INVESTIGATING, "I'm selecting the least-destructive evidence-supported next action.",
        )
        retry = state["decision"].next_action == SupervisorDecisionAction.RETRY_AGENT
        if retry:
            self._increment_retry(state, "recovery_strategy")
        try:
            finding = self.tools.run_strategy_agent(
                case_id, state["context"], force=state.get("force_refresh", False) or retry
            )
        except Exception as exc:
            return self._failed(state, "recovery_strategy", exc)
        self.tools.get_case_state(case_id).human_approval = None
        lifecycle = (
            CaseLifecycle.HUMAN_REVIEW
            if finding.primary_action.value == "human_review" else CaseLifecycle.ACTION_REQUIRED
        )
        self.tools.append_event(
            case_id, SupervisorEventType.STRATEGY_COMPLETED, "Recovery Strategy", lifecycle,
            f"The recommended action is {finding.primary_action.value}. No consequential action has been executed.",
            finding.evidence_ids,
        )
        return self._advanced(state, "strategy", "run_strategy_agent", "recovery_strategy")

    def _finalize(self, state: WorkflowState) -> WorkflowState:
        case_id = state["case_id"]
        decision = state["decision"]
        observation = self._observe(state)
        if decision.next_action == SupervisorDecisionAction.REQUEST_MISSING_DOCUMENT:
            ocr_failed = bool(observation["ocr_unavailable_documents"])
            lifecycle = CaseLifecycle.EXTRACTION_FAILED if ocr_failed else CaseLifecycle.WAITING_FOR_INFORMATION
            event_type = SupervisorEventType.MISSING_EVIDENCE
            message = decision.reason + " Please provide the requested readable document before continuing."
            tool = "request_missing_document"
        elif decision.next_action == SupervisorDecisionAction.REQUEST_PAYMENT_CONFIRMATION:
            lifecycle = CaseLifecycle.WAITING_FOR_INFORMATION
            event_type = SupervisorEventType.INFORMATION_REQUESTED
            message = decision.reason + " Please confirm the remittance or invoice reference before recovery continues."
            tool = "request_payment_confirmation"
        elif decision.next_action == SupervisorDecisionAction.RESOLVE_CASE:
            lifecycle = CaseLifecycle.RESOLVED
            event_type = SupervisorEventType.CASE_RESOLVED
            message = "Independent verification shows no outstanding balance. The case is resolved without collection action."
            tool = "resolve_case"
        elif decision.next_action == SupervisorDecisionAction.REQUEST_APPROVAL:
            lifecycle = CaseLifecycle.ACTION_REQUIRED
            event_type = SupervisorEventType.APPROVAL_REQUIRED
            message = "The investigation and verification are complete. A recovery recommendation is ready for your approval; nothing has been sent."
            tool = "request_human_approval"
        else:
            lifecycle = CaseLifecycle.HUMAN_REVIEW
            event_type = SupervisorEventType.HUMAN_REVIEW_REQUIRED
            message = decision.reason or "The investigation cannot continue safely without human review."
            tool = "request_human_review"
        self.tools.append_event(
            case_id, event_type, "Supervisor", lifecycle, message,
            RECOVERY_RECOMMENDATIONS.get(case_id).evidence_ids if case_id in RECOVERY_RECOMMENDATIONS else [],
        )
        updated = dict(state)
        updated["supervisor_message"] = message
        updated["route"] = [*state.get("route", []), decision.next_action.value.casefold()]
        updated["tools_used"] = [*state.get("tools_used", []), tool]
        return updated

    @staticmethod
    def _advanced(state: WorkflowState, node: str, tool: str, agent: str | None = None) -> WorkflowState:
        updated = dict(state)
        updated["route"] = [*state.get("route", []), node]
        updated["tools_used"] = [*state.get("tools_used", []), tool]
        if agent:
            updated["last_agent_run"] = agent
            failures = dict(state.get("failed_agents", {}))
            failures.pop(agent, None)
            updated["failed_agents"] = failures
        return updated

    def _failed(self, state: WorkflowState, agent: str, exc: Exception) -> WorkflowState:
        updated = dict(state)
        failures = dict(state.get("failed_agents", {}))
        failures[agent] = f"{type(exc).__name__}: {exc}"
        updated["failed_agents"] = failures
        attempt = state.get("retry_counts", {}).get(agent, 0) + 1
        self.tools.append_event(
            state["case_id"], SupervisorEventType.RETRY_SCHEDULED, "Supervisor",
            CaseLifecycle.INVESTIGATING,
            f"{agent.replace('_', ' ').title()} attempt {attempt} could not complete. The Supervisor will re-plan within the bounded retry policy.",
        )
        updated["last_agent_run"] = agent
        return self._advanced(updated, f"{AGENT_TARGETS.get(agent, agent)}_failed", "record_agent_failure")

    @staticmethod
    def _increment_retry(state: WorkflowState, agent: str) -> None:
        retries = dict(state.get("retry_counts", {}))
        retries[agent] = retries.get(agent, 0) + 1
        state["retry_counts"] = retries

    @staticmethod
    def _financial_summary(verification) -> SupervisorFinancialSummary | None:
        if verification is None or verification.financial_state is None:
            return None
        value = verification.financial_state
        return SupervisorFinancialSummary(
            invoice_amount=value.invoice_principal,
            verified_paid=value.verified_payments,
            approved_credits=value.approved_credits,
            verified_deductions=value.verified_contractual_deductions,
            verified_outstanding=value.verified_outstanding,
            is_final=value.is_final,
        )

    @staticmethod
    def _agent_summaries(case_id: str, state: WorkflowState) -> dict[str, SupervisorAgentSummary]:
        documents = [item for item in DOCUMENT_FINDINGS.values() if item.case_id == case_id]
        summaries: dict[str, SupervisorAgentSummary] = {}
        if documents:
            statuses = {item.extraction_status for item in documents}
            status = "ocr_unavailable" if "ocr_unavailable" in statuses else "partial" if "partial" in statuses else "failed" if "failed" in statuses else "completed"
            summaries["document"] = SupervisorAgentSummary(
                status=status, finding_count=len(documents), requires_review=status != "completed"
            )
        if case_id in PAYMENT_FINDINGS:
            finding = PAYMENT_FINDINGS[case_id]
            summaries["payment"] = SupervisorAgentSummary(
                status=finding.reconciliation_status, finding_count=len(finding.payments),
                requires_review=bool(finding.unresolved_issues),
            )
        if case_id in CONTRACT_FINDINGS:
            finding = CONTRACT_FINDINGS[case_id]
            summaries["contract"] = SupervisorAgentSummary(
                status=finding.analysis_status, finding_count=len(finding.rules),
                requires_review=finding.analysis_status != "completed",
            )
        elif "contract_intelligence" in state.get("skipped_agents", []):
            summaries["contract"] = SupervisorAgentSummary(status="skipped_missing_document", requires_review=True)
        if case_id in EVIDENCE_FINDINGS:
            finding = EVIDENCE_FINDINGS[case_id]
            summaries["evidence"] = SupervisorAgentSummary(
                status=finding.status, finding_count=len(finding.findings), requires_review=finding.requires_review
            )
        if case_id in VERIFICATION_FINDINGS:
            finding = VERIFICATION_FINDINGS[case_id]
            summaries["verification"] = SupervisorAgentSummary(
                status=finding.status.value, finding_count=len(finding.checks),
                requires_review=finding.human_review_required,
            )
        if case_id in RECOVERY_RECOMMENDATIONS:
            finding = RECOVERY_RECOMMENDATIONS[case_id]
            summaries["recovery"] = SupervisorAgentSummary(
                status=finding.primary_action.value, finding_count=1,
                requires_review=finding.requires_human_approval,
            )
        return summaries

    def chat(self, case_id: str, text: str) -> SupervisorChatResponse:
        self.tools.get_case_state(case_id)
        conversation = SUPERVISOR_CONVERSATIONS.setdefault(case_id, [])
        conversation.append(SupervisorChatMessage(
            message_id=f"msg-{uuid.uuid4()}", case_id=case_id, role="user", content=text,
        ))
        answer, tools_used, evidence_ids = self._answer(case_id, text)
        assistant = SupervisorChatMessage(
            message_id=f"msg-{uuid.uuid4()}",
            case_id=case_id,
            role="assistant",
            content=answer,
            tools_used=tools_used,
            evidence_ids=evidence_ids,
            structured_response=self._structure_response(case_id, answer, tools_used, evidence_ids, text),
        )
        conversation.append(assistant)
        return SupervisorChatResponse(case_id=case_id, message=assistant, conversation=list(conversation))

    def _structure_response(
        self, case_id: str, answer: str, tools_used: list[str], evidence_ids: list[str],
        user_message: str = "",
    ) -> SupervisorStructuredResponse:
        verification = self.tools.get_verification(case_id)
        recommendation = self.tools.get_recommendation(case_id)
        financial: dict[str, str] = {}
        if "calculate_current_outstanding" in tools_used and verification and verification.financial_state:
            state = verification.financial_state
            financial = {
                "invoice": str(state.invoice_principal),
                "verified_payments": str(state.verified_payments),
                "valid_credits": str(state.approved_credits),
                "contractual_deductions": str(state.verified_contractual_deductions),
                "outstanding": str(state.verified_outstanding),
            }
        elif verification and verification.financial_state:
            state = verification.financial_state
            financial = {
                "invoice": str(state.invoice_principal),
                "verified_payments": str(state.verified_payments),
                "valid_credits": str(state.approved_credits),
                "contractual_deductions": str(state.verified_contractual_deductions),
                "outstanding": str(state.verified_outstanding),
            }
        source_map = {
            "get_document_findings": "document_intelligence",
            "get_payment_summary": "payment_reconciliation",
            "get_contract_summary": "contract_intelligence",
            "get_evidence_findings": "evidence",
            "get_evidence_for_claim": "evidence",
            "get_evidence": "evidence",
            "get_verification": "verification",
            "get_recommendation": "recovery_strategy",
            "calculate_current_outstanding": "verification",
            "rerun_verification": "verification",
        }
        sources = sorted({source_map[item] for item in tools_used if item in source_map})
        if not sources:
            sources = ["supervisor"]
        risks = list(verification.unresolved_conflicts[:4]) if verification else []
        next_steps = []
        if recommendation:
            next_steps.append(f"Review the proposed {recommendation.primary_action.value.replace('_', ' ')} action.")

        # Determine agent_checks from completed findings
        agent_checks: list[str] = []
        from services.store import (
            DOCUMENT_FINDINGS, PAYMENT_FINDINGS, CONTRACT_FINDINGS,
            EVIDENCE_FINDINGS, VERIFICATION_FINDINGS, RECOVERY_RECOMMENDATIONS,
        )
        if any(item.case_id == case_id for item in DOCUMENT_FINDINGS.values()):
            agent_checks.append("Document Intelligence")
        if case_id in PAYMENT_FINDINGS:
            agent_checks.append("Payment Reconciliation")
        if case_id in CONTRACT_FINDINGS:
            agent_checks.append("Contract Intelligence")
        if case_id in EVIDENCE_FINDINGS:
            agent_checks.append("Evidence")
        if case_id in VERIFICATION_FINDINGS:
            agent_checks.append("Verification")
        if case_id in RECOVERY_RECOMMENDATIONS:
            agent_checks.append("Recovery Strategy")

        # Determine answer_type based on message and tools
        msg_lower = user_message.casefold()
        is_investigation = (
            "investigat" in msg_lower
            or "ai_powered_analysis" in tools_used
            and any(k in tools_used for k in ("get_recommendation", "calculate_current_outstanding"))
        )
        is_financial = "calculate_current_outstanding" in tools_used or (
            any(w in msg_lower for w in ("outstanding", "how much", "amount", "balance", "breakdown"))
            and "get_recommendation" not in tools_used
        )
        is_evidence = any(k in tools_used for k in ("get_evidence", "get_evidence_findings", "get_evidence_for_claim"))
        is_conflict = "get_conflicts" in tools_used or "conflict" in msg_lower
        is_recommendation = "get_recommendation" in tools_used and any(
            w in msg_lower for w in ("what should", "recommend", "prepare", "action", "do next")
        )

        if is_investigation and agent_checks:
            answer_type = "INVESTIGATION_SUMMARY"
        elif is_financial and not is_investigation:
            answer_type = "FINANCIAL_SUMMARY"
        elif is_evidence and not is_investigation:
            answer_type = "EVIDENCE_SUMMARY"
        elif is_conflict and not is_investigation:
            answer_type = "CONFLICT_SUMMARY"
        elif is_recommendation and not is_investigation:
            answer_type = "RECOMMENDATION"
        else:
            answer_type = "TEXT"

        return SupervisorStructuredResponse(
            answer=answer,
            summary=answer.split(".", 1)[0].strip() or answer,
            answer_type=answer_type,
            agent_checks=agent_checks,
            key_findings=[answer],
            financial_breakdown=financial,
            evidence=evidence_ids,
            risks=risks,
            recommended_action=recommendation.primary_action.value if recommendation else None,
            next_steps=next_steps,
            source_agents=sources,
            confidence=(recommendation.confidence if recommendation else 0.85),
        )

    def _answer(self, case_id: str, text: str) -> tuple[str, list[str], list[str]]:
        # Retrieve the minimum case data before any open-ended language generation.
        grounded = self._keyword_answer(case_id, text)
        if grounded[1]:
            return grounded
        if get_settings().gemini_configured:
            answer, tools, evidence = self._ai_answer(case_id, text)
            if answer:
                return answer, tools, evidence
        return grounded
    
    def _ai_answer(self, case_id: str, text: str) -> tuple[str | None, list[str], list[str]]:
        """Generate intelligent answer using Gemini with business-English instructions and conversation history."""
        if not GeminiCircuitBreaker.available():
            return None, [], []
        try:
            from google import genai
            from google.genai import types
        except ImportError:
            return None, [], []

        # Gather case context
        summary = self.tools.get_case_summary(case_id)
        evidence = self.tools.get_evidence(case_id)
        recommendation = self.tools.get_recommendation(case_id)
        verification = self.tools.get_verification(case_id)
        timeline = self.tools.get_timeline(case_id)

        # Build financial state prose
        financial_prose = "No verified financial state yet."
        if verification and verification.financial_state:
            fs = verification.financial_state
            financial_prose = (
                f"Original invoice: {fs.invoice_principal}. "
                f"Verified payments received: {fs.verified_payments}. "
                f"Approved credits: {fs.approved_credits}. "
                f"Verified amount to recover: {fs.verified_outstanding}."
            )

        # Build recommendation prose
        rec_prose = "No recommendation yet."
        if recommendation:
            action_labels = {
                "payment_followup": "Follow up for payment",
                "correct_invoice": "Correct the invoice",
                "negotiate": "Negotiate payment",
                "dispute_resolution": "Resolve the dispute",
                "human_review": "Needs your decision",
                "friendly_reminder": "Send a friendly payment reminder",
                "final_demand_preparation": "Prepare a formal payment demand for review",
                "escalation_preparation": "Prepare escalation for review",
                "request_missing_document": "Request the missing document",
                "reconcile_payment": "Reconcile the payment",
                "request_payment_confirmation": "Request payment confirmation",
            }
            action_label = action_labels.get(recommendation.primary_action.value, recommendation.primary_action.value.replace("_", " ").title())
            rec_prose = f"Recommended next step: {action_label}. {recommendation.rationale} (Confidence: {round(recommendation.confidence * 100)}%)"

        # Build conversation history for multi-turn context
        conversation = SUPERVISOR_CONVERSATIONS.get(case_id, [])
        history_lines = []
        for msg in conversation[:-1]:  # exclude the current user message we just added
            role = "You" if msg.role == "user" else "Vasool Raja"
            history_lines.append(f"{role}: {msg.content[:300]}")
        history_text = "\n".join(history_lines[-10:]) if history_lines else "(no prior messages)"

        timeline_data = [item.model_dump(mode="json") for item in timeline[-5:]] if timeline else []
        context = f"""== CASE INFORMATION ==
Case ID: {summary['case_id']}
Customer: {summary['customer']}

== FINANCIAL STATE ==
{financial_prose}

== RECOMMENDATION ==
{rec_prose}

== EVIDENCE ==
{f'There are {len(evidence)} evidence items linked to this case.' if evidence else 'No evidence yet.'}

== RECENT INVESTIGATION EVENTS ==
{json.dumps(timeline_data, indent=2)}

== PRIOR CONVERSATION ==
{history_text}

== CURRENT USER QUESTION ==
{text}"""

        instruction = (
            "You are Vasool Raja, a receivables recovery assistant for small and medium businesses. "
            "Your job is to help business owners and finance managers understand their outstanding receivables and decide what to do. "
            "\n\nRules you must always follow:"
            "\n1. Speak in plain, clear business English. No technical jargon."
            "\n2. Never expose internal system values like PAYMENT_MISMATCH, MISSING_EVIDENCE, CONFLICT_RESOLVED, HUMAN_REVIEW_REQUIRED, etc. Use plain English instead."
            "\n3. Never invent facts. If information is not available, say so simply."
            "\n4. Explain numbers clearly. Use Indian currency formatting (e.g., ₹9.5 lakh, ₹48 lakh)."
            "\n5. Reference the prior conversation so your answer makes sense in context."
            "\n6. Keep answers focused and concise — answer exactly what was asked."
            "\n7. If the user asks what they should do, recommend a specific next step but always note that human approval is required before any formal action."
            "\n8. If the user asks 'why', explain the reason in one or two clear sentences."
            "\n9. Never use agent names (Document Intelligence Agent, etc.) when talking to the user — say 'we checked' or 'the records show' instead."
            "\n10. Mention evidence or documents when relevant, but describe them plainly (e.g., 'the invoice', 'the bank records', 'the contract')."
        )

        try:
            client = genai.Client(
                api_key=get_settings().gemini_api_key,
                http_options=types.HttpOptions(timeout=15_000),
            )
            response = client.models.generate_content(
                model=get_settings().gemini_model,
                contents=context,
                config=types.GenerateContentConfig(
                    system_instruction=instruction,
                    temperature=0.25,
                    max_output_tokens=600,
                ),
            )
            answer = response.text if response else None
            if answer:
                GeminiCircuitBreaker.record_success()
                # Determine which tools were implicitly used
                tools_used = ["ai_powered_analysis"]
                if any(w in text.lower() for w in ("evidence", "prove", "document", "support")):
                    tools_used.append("get_evidence")
                if any(w in text.lower() for w in ("recommend", "action", "do", "should", "next")):
                    tools_used.append("get_recommendation")
                if any(w in text.lower() for w in ("verify", "check", "confirm", "outstanding", "how much", "amount")):
                    tools_used.append("calculate_current_outstanding")
                if any(w in text.lower() for w in ("conflict", "dispute", "disagree", "mismatch")):
                    tools_used.append("get_conflicts")

                # Return top evidence document IDs if available
                evidence_ids = []
                if evidence:
                    for item in evidence[:5]:
                        if hasattr(item, 'document_id'):
                            evidence_ids.append(item.document_id)
                        elif isinstance(item, dict) and 'document_id' in item:
                            evidence_ids.append(item['document_id'])

                return answer, tools_used, evidence_ids
        except Exception as exc:
            GeminiCircuitBreaker.record_failure(exc)
            return None, [], []

        return None, [], []
    
    def _keyword_answer(self, case_id: str, text: str) -> tuple[str, list[str], list[str]]:
        query = text.casefold().strip()
        if "which cases need" in query and "investigat" in query:
            cases = self.tools.get_attention_cases()
            labels = ", ".join(item["case_id"] for item in cases[:12]) or "none"
            return f"Cases requiring investigation or action: {labels}.", ["get_attention_cases"], []
        if "which cases" in query and "missing evidence" in query:
            cases = self.tools.get_cases_with_missing_evidence()
            labels = ", ".join(item["case_id"] for item in cases) or "none"
            return f"Cases with missing evidence: {labels}.", ["get_cases_with_missing_evidence"], []
        if "payment mismatch" in query or "payment mismatches" in query:
            cases = self.tools.get_payment_mismatch_cases()
            labels = ", ".join(item["case_id"] for item in cases) or "none"
            return f"Cases with payment reconciliation mismatches: {labels}.", ["get_payment_mismatch_cases"], []
        if "which cases" in query and "unresolved conflict" in query:
            cases = self.tools.get_unresolved_conflict_cases()
            labels = ", ".join(item["case_id"] for item in cases) or "none"
            return f"Cases with unresolved conflicts: {labels}.", ["get_unresolved_conflict_cases"], []
        if "money" in query and "at risk" in query:
            summary = self.tools.get_dashboard_statistics()
            return f"Current verified money at risk is {summary['total_outstanding']} across {summary['attention_cases']} attention cases.", ["get_dashboard_statistics"], []
        if "requires my approval" in query or "require my approval" in query:
            summary = self.tools.get_dashboard_statistics()
            return f"{summary['pending_approval']} investigated cases currently require a human approval decision.", ["get_dashboard_statistics"], []
        if "highest-risk" in query or "highest risk" in query:
            cases = self.tools.get_high_risk_cases()
            labels = ", ".join(item["case_id"] for item in cases) or "none currently classified high risk"
            return f"High-risk cases: {labels}.", ["get_high_risk_cases"], []
        if "over 90" in query or "older than 90" in query:
            cases = self.tools.get_cases_overdue(90)
            labels = ", ".join(item["case_id"] for item in cases) or "none in the investigated set"
            return f"Investigated cases over 90 days overdue: {labels}.", ["get_cases_overdue"], []
        if "run verification" in query or "verify again" in query:
            finding = self.tools.rerun_verification(case_id)
            amount = finding.financial_state.verified_outstanding if finding.financial_state else "unavailable"
            return f"Verification reran from preserved evidence. Status: {finding.status.value}; verified outstanding: {amount}.", ["rerun_verification"], self._verification_evidence(finding)
        if "recalculate" in query or "how much" in query or "outstanding" in query:
            state = self.tools.calculate_current_outstanding(case_id)
            if state is None:
                return "No verified financial state is available yet. Start the investigation first.", ["calculate_current_outstanding"], []
            return (
                f"Verified outstanding principal: {state.verified_outstanding}. Calculation: {state.invoice_principal} - "
                f"{state.verified_payments} payments - {state.approved_credits} credits - "
                f"{state.verified_contractual_deductions} contractual deductions.",
                ["calculate_current_outstanding"], [],
            )
        if "document agent" in query or "document intelligence" in query:
            findings = [
                item for item in DOCUMENT_FINDINGS.values() if item.case_id == case_id
            ]
            if not findings:
                return "No Document Intelligence finding is available yet.", ["get_document_findings"], []
            completed = sum(item.extraction_status == "completed" for item in findings)
            low_confidence = sum(item.classification_confidence < 0.7 for item in findings)
            ids = [citation.evidence_id for item in findings for citation in item.evidence]
            return (
                f"Document Intelligence processed {len(findings)} documents; {completed} completed and "
                f"{low_confidence} require confidence review.",
                ["get_document_findings"], ids[:8],
            )
        if "payment agent" in query or "payment reconciliation" in query or "payment mismatch" in query:
            finding = self.tools.get_payment_summary(case_id)
            if finding is None:
                return "No Payment Reconciliation finding is available yet.", ["get_payment_summary"], []
            summary = finding.financial_summary
            ids = [citation.evidence_id for citation in finding.evidence]
            return (
                f"Payment Reconciliation verified {summary.verified_payments} in payments and "
                f"{summary.approved_credits} in credits. Unapplied payments are "
                f"{summary.unapplied_payments}; current outstanding is {summary.verified_outstanding}.",
                ["get_payment_summary"], ids[:8],
            )
        if "evidence" in query and any(word in query for word in ("contradict", "support", "claim", "customer")):
            claims = self.tools.get_evidence_for_claim(case_id, query)
            if not claims:
                return "No matching Evidence Agent claim is available yet.", ["get_evidence_for_claim"], []
            relevant = [
                claim for claim in claims
                if claim["status"] in {"contradicted", "conflicting", "ambiguous", "missing_evidence"}
            ] or claims
            summary = "; ".join(f"{item['claim']} ({item['status']})" for item in relevant[:4])
            ids = [
                link["evidence_id"] for item in relevant
                for link in (*item["supporting_evidence"], *item["contradicting_evidence"])
            ]
            return f"Evidence Agent findings: {summary}.", ["get_evidence_for_claim"], list(dict.fromkeys(ids))[:8]
        if "show" in query and "evidence" in query:
            evidence = self.tools.get_evidence(case_id)
            ids = [item["evidence_id"] for item in evidence]
            summary = "; ".join(
                f"{item['document_name']} ({item.get('section') or item.get('location') or 'source'}): {item['extracted_text'][:120]}"
                for item in evidence[:8]
            )
            return f"I found {len(evidence)} cited evidence items. {summary}", ["get_evidence"], ids[:8]
        if "evidence agent" in query:
            finding = self.tools.get_evidence_findings(case_id)
            if finding is None:
                return "No Evidence Agent finding is available yet.", ["get_evidence_findings"], []
            stats = finding.statistics
            ids = sorted({link.evidence_id for link in finding.evidence})
            return (
                f"Evidence Agent evaluated {stats.total_claims} claims: {stats.supported_claims} supported, "
                f"{stats.contradicted_claims} contradicted, {stats.conflicting_claims} conflicting, "
                f"and {stats.missing_evidence_claims} missing evidence.",
                ["get_evidence_findings"], ids[:8],
            )
        if "contract" in query or "clause" in query:
            finding = self.tools.get_contract_summary(case_id)
            if finding is None:
                return "No Contract finding is available yet.", ["get_contract_summary"], []
            supported = [rule for rule in finding.rules if rule.status.value != "not_found"]
            text_value = "; ".join(f"{rule.category.value}: {rule.status.value}" for rule in supported)
            ids = [item for rule in supported for item in rule.evidence_ids]
            return f"Based on the supplied contract: {text_value}. This is not definitive legal advice.", ["get_contract_summary"], ids
        if "missing" in query:
            finding = self.tools.get_verification(case_id)
            values = finding.missing_evidence if finding else ["Verification has not run."]
            return f"Missing evidence: {'; '.join(values) if values else 'none identified' }.", ["get_verification"], []
        if "conflict" in query or "why was verification" in query:
            conflicts = self.tools.get_conflicts(case_id)
            return f"Verification was used to independently check these conflicts: {'; '.join(conflicts) if conflicts else 'no unresolved conflicts remain'}.", ["get_conflicts"], []
        if (
            "what should" in query
            or "negotiation" in query
            or "escalation" in query
            or ("recommendation" in query and ("why" in query or "rationale" in query))
            or query == "why?"
        ):
            finding = self.tools.get_recommendation(case_id)
            if finding is None:
                return "No recommendation is available yet. Start the investigation first.", ["get_recommendation"], []
            return f"Recommended action: {finding.primary_action.value}. {finding.rationale} Human approval is required.", ["get_recommendation"], finding.evidence_ids
        if "prepare" in query and ("reminder" in query or "draft" in query):
            draft = self.tools.prepare_recovery_draft(case_id)
            if draft is None:
                return "No safe external draft is available for the current recommendation; human review is required.", ["prepare_recovery_draft"], []
            return f"Draft prepared but not sent. Subject: {draft.subject}\n\n{draft.body}", ["prepare_recovery_draft"], []
        if "which agent" in query:
            findings = self.tools.get_agent_findings(case_id)
            return f"Completed agent findings: {', '.join(findings)}.", ["get_agent_findings"], []
        if "timeline" in query or "what is happening" in query or "status" in query:
            summary = self.tools.get_case_summary(case_id)
            timeline = self.tools.get_timeline(case_id)
            return (
                f"Case lifecycle: {summary['lifecycle']}. Verification: {summary['verification_status'] or 'not run'}. "
                f"Recommendation: {summary['recommended_action'] or 'not ready'}. {len(timeline)} real workflow events are recorded.",
                ["get_case_summary", "get_timeline"], [],
            )
        return (
            "I can report case status, verified outstanding, evidence, conflicts, contract clauses, recommendation rationale, rerun Verification, or prepare the approved draft type. I will not invent case facts.",
            [], [],
        )

    def apply_approval(self, case_id: str, request: SupervisorApprovalRequest) -> SupervisorRunResult:
        state = self.tools.get_case_state(case_id)
        if case_id not in RECOVERY_RECOMMENDATIONS or case_id not in SUPERVISOR_RUNS:
            raise ValueError("No recommendation is awaiting approval")
        state.human_approval = request.decision
        if request.decision == "approved":
            event_type = SupervisorEventType.APPROVED
            lifecycle = CaseLifecycle.APPROVED
            message = "The recommendation was approved. No external action was executed automatically."
            returned_decision = SUPERVISOR_RUNS[case_id].decision
            recommendation = RECOVERY_RECOMMENDATIONS[case_id]
            human_review_required = False
            approval_required = False
            next_step = "Use the existing copy, mailto, or WhatsApp link manually if appropriate."
        elif request.decision == "rejected":
            event_type = SupervisorEventType.REJECTED
            lifecycle = CaseLifecycle.INVESTIGATING
            message = "The recommendation was rejected and returned to Supervisor planning. Nothing was sent."
            returned_decision = self._decision(
                SupervisorDecisionAction.PROCEED_TO_STRATEGY,
                "recovery_strategy",
                "The rejected recommendation must be reconsidered before another approval request can be made.",
            )
            recommendation = None
            human_review_required = True
            approval_required = False
            next_step = "Provide revised recovery context, then run the Supervisor again."
        else:
            event_type = SupervisorEventType.REVISION_REQUESTED
            lifecycle = CaseLifecycle.INVESTIGATING
            message = "Changes were requested and the case returned to Supervisor planning. Nothing was sent."
            returned_decision = self._decision(
                SupervisorDecisionAction.PROCEED_TO_STRATEGY,
                "recovery_strategy",
                "The requested changes must be incorporated before another approval request can be made.",
            )
            recommendation = None
            human_review_required = True
            approval_required = False
            next_step = "Add the requested change to the recovery context, then run the Supervisor again."
        if request.note:
            message += f" Reviewer note: {request.note}"
        self.tools.append_event(case_id, event_type, "Supervisor", lifecycle, message)
        if request.decision != "approved":
            RECOVERY_RECOMMENDATIONS.pop(case_id, None)
            state.agent_findings.pop("recovery_strategy", None)
            self.tools.append_event(
                case_id,
                SupervisorEventType.REPLAN_REQUESTED,
                "Supervisor",
                lifecycle,
                "The previous recommendation was cleared so the next investigation can re-plan from verified evidence and the reviewer context.",
            )
        previous = SUPERVISOR_RUNS[case_id]
        updated = previous.model_copy(update={
            "lifecycle": lifecycle,
            "case_status": lifecycle,
            "events": list(SUPERVISOR_EVENTS[case_id]),
            "supervisor_message": message,
            "decision": returned_decision,
            "recommendation": recommendation,
            "approval_required": approval_required,
            "human_review_required": human_review_required,
            "reason": returned_decision.reason if returned_decision else previous.reason,
            "next_step_for_human": next_step,
        })
        SUPERVISOR_RUNS[case_id] = updated
        return updated

    @staticmethod
    def _verification_evidence(finding) -> list[str]:
        return sorted({evidence_id for check in finding.checks for evidence_id in check.evidence_ids})
