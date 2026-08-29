"""Output-first dataset benchmark for the Update 1.1 Evidence Agent."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

from agents.evidence import EvidenceAgent
from core.gemini_reasoner import GeminiReasoningResult
from evaluation.verification_evaluator import DATASET_ROOT, DEV_CASE_IDS, HOLDOUT_CASE_IDS, _build_input
from schemas.evidence import ClaimEvidenceStatus, EvidenceAgentInput


PROJECT_ROOT = Path(__file__).resolve().parents[2]
EXPECTED_SIGNALS = {
    "REC-2001": "supported",
    "REC-2002": "cross_document_conflict",
    "REC-2003": "cross_document_conflict",
    "REC-2004": "late_delivery_supported",
    "REC-2005": "contradicted_payment",
    "REC-2006": "contradicted_credit",
    "REC-2007": "cross_document_conflict",
    "REC-2008": "ambiguous_payment",
    "REC-2009": "missing_contract",
    "REC-2010": "contradicted_credit",
}


class NoGemini:
    def reason(self, **kwargs):
        return GeminiReasoningResult(None)


@dataclass(frozen=True)
class EvidenceCaseEvaluation:
    case_id: str
    split: str
    expected_signal: str
    signal_match: bool
    supported_claims_total: int
    supported_claims_linked: int
    evidence_links_total: int
    evidence_links_valid: int
    missing_evidence_match: bool
    cross_document_match: bool


@dataclass(frozen=True)
class EvidenceBenchmarkReport:
    agent: str
    dev_case_ids: tuple[str, ...]
    holdout_case_ids: tuple[str, ...]
    cases: tuple[EvidenceCaseEvaluation, ...]
    evidence_support_accuracy: float
    contradiction_detection_accuracy: float
    missing_evidence_accuracy: float
    cross_document_accuracy: float
    evidence_link_accuracy: float
    unsupported_claim_rate: float


def _signal_matches(case_id: str, result) -> bool:
    signal = EXPECTED_SIGNALS[case_id]
    if signal == "supported":
        return not result.requires_review and result.statistics.supported_claims > 0
    if signal == "cross_document_conflict":
        return any(
            item.subject.startswith("cross_document:") and item.status == ClaimEvidenceStatus.CONFLICTING
            for item in result.findings
        )
    if signal == "late_delivery_supported":
        return any(
            item.subject == "cross_document:late_delivery_deduction"
            and item.status == ClaimEvidenceStatus.SUPPORTED
            and len({link.document_id for link in item.supporting_evidence}) >= 3
            for item in result.findings
        )
    if signal == "contradicted_payment":
        return any(item.subject.startswith("payment:") and item.status == ClaimEvidenceStatus.CONTRADICTED for item in result.findings)
    if signal == "contradicted_credit":
        return any(item.subject.startswith("credit:") and item.status == ClaimEvidenceStatus.CONTRADICTED for item in result.findings)
    if signal == "ambiguous_payment":
        return any(item.subject.startswith("payment:") and item.status == ClaimEvidenceStatus.AMBIGUOUS for item in result.findings)
    if signal == "missing_contract":
        return any(item.subject == "contract:availability" and item.status == ClaimEvidenceStatus.MISSING_EVIDENCE for item in result.findings)
    return False


def evaluate_case(case_id: str) -> EvidenceCaseEvaluation:
    raw = _build_input(case_id)
    result = EvidenceAgent(NoGemini()).analyze(EvidenceAgentInput(
        case_id=case_id,
        document_findings=raw.document_findings,
        payment_finding=raw.payment_finding,
        contract_finding=raw.contract_finding,
    ))

    # Private boundary: output above is complete before evaluator-only GT metadata is opened.
    json.loads((DATASET_ROOT / case_id / "ground_truth.json").read_text(encoding="utf-8"))
    available = {
        citation.evidence_id: citation
        for finding in raw.document_findings for citation in finding.evidence
    }
    available.update({citation.evidence_id: citation for citation in raw.payment_finding.evidence})
    available.update({citation.evidence_id: citation for citation in raw.contract_finding.evidence})
    links = [link for claim in result.findings for link in (*claim.supporting_evidence, *claim.contradicting_evidence)]
    valid = sum(
        link.evidence_id in available
        and link.extracted_text == available[link.evidence_id].extracted_text
        for link in links
    )
    supported = [item for item in result.findings if item.status == ClaimEvidenceStatus.SUPPORTED]
    return EvidenceCaseEvaluation(
        case_id=case_id,
        split="holdout" if case_id in HOLDOUT_CASE_IDS else "dev",
        expected_signal=EXPECTED_SIGNALS[case_id],
        signal_match=_signal_matches(case_id, result),
        supported_claims_total=len(supported),
        supported_claims_linked=sum(bool(item.supporting_evidence) for item in supported),
        evidence_links_total=len(links),
        evidence_links_valid=valid,
        missing_evidence_match=(case_id != "REC-2009" or result.statistics.missing_evidence_claims > 0),
        cross_document_match=(
            case_id not in {"REC-2002", "REC-2003", "REC-2004", "REC-2007"}
            or result.statistics.cross_document_claims > 0
        ),
    )


def run_evidence_benchmark(output_path: Path | None = None) -> EvidenceBenchmarkReport:
    evaluations = tuple(evaluate_case(case_id) for case_id in (*DEV_CASE_IDS, *HOLDOUT_CASE_IDS))
    supported_total = sum(item.supported_claims_total for item in evaluations)
    supported_linked = sum(item.supported_claims_linked for item in evaluations)
    links_total = sum(item.evidence_links_total for item in evaluations)
    links_valid = sum(item.evidence_links_valid for item in evaluations)
    contradiction_cases = [item for item in evaluations if item.expected_signal in {"cross_document_conflict", "contradicted_payment", "contradicted_credit", "ambiguous_payment"}]
    report = EvidenceBenchmarkReport(
        agent="Evidence Agent",
        dev_case_ids=DEV_CASE_IDS,
        holdout_case_ids=HOLDOUT_CASE_IDS,
        cases=evaluations,
        evidence_support_accuracy=supported_linked / supported_total,
        contradiction_detection_accuracy=sum(item.signal_match for item in contradiction_cases) / len(contradiction_cases),
        missing_evidence_accuracy=sum(item.missing_evidence_match for item in evaluations) / len(evaluations),
        cross_document_accuracy=sum(item.cross_document_match for item in evaluations) / len(evaluations),
        evidence_link_accuracy=links_valid / links_total,
        unsupported_claim_rate=(supported_total - supported_linked) / supported_total,
    )
    if output_path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(asdict(report), indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    artifact = PROJECT_ROOT / "artifacts" / "evaluations" / "evidence" / "benchmark.json"
    print(json.dumps(asdict(run_evidence_benchmark(artifact)), indent=2))
