"""Private, post-output benchmark for the Verification Agent."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from decimal import Decimal
from pathlib import Path

from agents.contract_intelligence import ContractIntelligenceAgent
from agents.document_intelligence import DocumentIntelligenceAgent
from agents.payment_reconciliation import PaymentReconciliationAgent
from agents.verification import VerificationAgent
from contract_processing.loader import contract_paths
from financial_engine.calculations import calculate_verified_recovery_balance
from payment_processing.loader import load_payment_case
from schemas.verification import VerificationInput, VerificationStatus
from verification_processing.loader import raw_case_paths, source_snapshots


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATASET_ROOT = PROJECT_ROOT / "demo_data" / "source" / "RecoverOS_Dataset" / "cases"
HOLDOUT_CASE_IDS = ("REC-2007", "REC-2009")
DEV_CASE_IDS = tuple(
    case_id
    for case_id in sorted(path.name for path in DATASET_ROOT.iterdir() if path.is_dir())
    if case_id not in HOLDOUT_CASE_IDS
)
EXPECTED_STATUSES = {
    "REC-2001": VerificationStatus.VERIFIED,
    "REC-2002": VerificationStatus.CONFLICT_RESOLVED,
    "REC-2003": VerificationStatus.CONFLICT_RESOLVED,
    "REC-2004": VerificationStatus.CONFLICT_RESOLVED,
    "REC-2005": VerificationStatus.HUMAN_REVIEW_REQUIRED,
    "REC-2006": VerificationStatus.CONFLICT_RESOLVED,
    "REC-2007": VerificationStatus.HUMAN_REVIEW_REQUIRED,
    "REC-2008": VerificationStatus.HUMAN_REVIEW_REQUIRED,
    "REC-2009": VerificationStatus.INSUFFICIENT_EVIDENCE,
    "REC-2010": VerificationStatus.HUMAN_REVIEW_REQUIRED,
}


@dataclass(frozen=True)
class VerificationCaseEvaluation:
    case_id: str
    split: str
    status_match: bool
    outstanding_match: bool | None
    arithmetic_match: bool
    escalation_match: bool
    citation_total: int
    citation_valid: int


@dataclass(frozen=True)
class VerificationBenchmarkReport:
    agent: str
    dev_case_ids: tuple[str, ...]
    holdout_case_ids: tuple[str, ...]
    cases: tuple[VerificationCaseEvaluation, ...]
    status_accuracy: float
    verified_outstanding_accuracy: float
    arithmetic_accuracy: float
    human_escalation_accuracy: float
    citation_accuracy: float
    unsupported_claim_rate: float


def _normalise(value: str) -> str:
    return " ".join(value.casefold().split())


def _build_input(case_id: str) -> VerificationInput:
    case_dir = DATASET_ROOT / case_id
    paths = raw_case_paths(case_dir)
    return VerificationInput(
        case_id=case_id,
        document_findings=DocumentIntelligenceAgent().analyze_many(case_id, paths).findings,
        payment_finding=PaymentReconciliationAgent().reconcile(load_payment_case(case_id, case_dir)),
        contract_finding=ContractIntelligenceAgent().analyze_paths(case_id, contract_paths(case_dir)),
        sources=source_snapshots(paths),
    )


def _expected_outstanding(ground_truth: dict) -> Decimal | None:
    value = ground_truth.get("verified_outstanding_confirmed", ground_truth.get("verified_outstanding"))
    return Decimal(str(value)) if isinstance(value, (int, float)) else None


def _citation_score(data: VerificationInput) -> tuple[int, int]:
    sources = {source.document_name: source for source in data.sources}
    citations = [citation for finding in data.document_findings for citation in finding.evidence]
    citations.extend(data.payment_finding.evidence)
    citations.extend(data.contract_finding.evidence)
    unique = {citation.evidence_id: citation for citation in citations}
    valid = 0
    for citation in unique.values():
        source = sources.get(citation.document_name)
        if source is None:
            continue
        pages = [page for page in source.pages if citation.page is None or page.page == citation.page]
        if any(_normalise(citation.extracted_text) in _normalise(page.text) for page in pages):
            valid += 1
    return valid, len(unique)


def evaluate_case(case_id: str) -> VerificationCaseEvaluation:
    data = _build_input(case_id)
    finding = VerificationAgent().verify(data)

    # Private boundary: all specialist and verification output exists before this read.
    ground_truth = json.loads((DATASET_ROOT / case_id / "ground_truth.json").read_text(encoding="utf-8"))
    expected_outstanding = _expected_outstanding(ground_truth)
    state = finding.financial_state
    arithmetic_match = bool(state) and state.verified_outstanding == calculate_verified_recovery_balance(
        state.invoice_principal,
        state.verified_payments,
        state.approved_credits,
        state.verified_contractual_deductions,
    )
    expected_escalation = EXPECTED_STATUSES[case_id] in {
        VerificationStatus.HUMAN_REVIEW_REQUIRED,
        VerificationStatus.INSUFFICIENT_EVIDENCE,
        VerificationStatus.CONFLICT_UNRESOLVED,
    }
    citation_valid, citation_total = _citation_score(data)
    return VerificationCaseEvaluation(
        case_id=case_id,
        split="holdout" if case_id in HOLDOUT_CASE_IDS else "dev",
        status_match=finding.status == EXPECTED_STATUSES[case_id],
        outstanding_match=None if expected_outstanding is None else state is not None and state.verified_outstanding == expected_outstanding,
        arithmetic_match=arithmetic_match,
        escalation_match=finding.human_review_required == expected_escalation,
        citation_total=citation_total,
        citation_valid=citation_valid,
    )


def run_verification_benchmark(output_path: Path | None = None) -> VerificationBenchmarkReport:
    evaluations = tuple(evaluate_case(case_id) for case_id in (*DEV_CASE_IDS, *HOLDOUT_CASE_IDS))
    numeric_checks = [item.outstanding_match for item in evaluations if item.outstanding_match is not None]
    citation_total = sum(item.citation_total for item in evaluations)
    citation_valid = sum(item.citation_valid for item in evaluations)
    report = VerificationBenchmarkReport(
        agent="Verification Agent",
        dev_case_ids=DEV_CASE_IDS,
        holdout_case_ids=HOLDOUT_CASE_IDS,
        cases=evaluations,
        status_accuracy=sum(item.status_match for item in evaluations) / len(evaluations),
        verified_outstanding_accuracy=sum(bool(item) for item in numeric_checks) / len(numeric_checks),
        arithmetic_accuracy=sum(item.arithmetic_match for item in evaluations) / len(evaluations),
        human_escalation_accuracy=sum(item.escalation_match for item in evaluations) / len(evaluations),
        citation_accuracy=citation_valid / citation_total,
        unsupported_claim_rate=(citation_total - citation_valid) / citation_total,
    )
    if output_path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(asdict(report), indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    artifact = PROJECT_ROOT / "artifacts" / "evaluations" / "verification" / "benchmark.json"
    print(json.dumps(asdict(run_verification_benchmark(artifact)), indent=2))

