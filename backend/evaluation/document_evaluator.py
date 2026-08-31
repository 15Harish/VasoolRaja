"""Private, post-output benchmark for the Document Intelligence Agent.

The agent sees raw case documents only. This module reads ground_truth.json only
after the agent result has been constructed, preserving the evaluation boundary.
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path

from agents.document_intelligence import DocumentIntelligenceAgent
from schemas.document_intelligence import DocumentFinding
from services.demo import active_case_directories


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATASET_ROOT = PROJECT_ROOT / "demo_data" / "source" / "RecoverOS_Dataset" / "cases"
HOLDOUT_CASE_IDS = ("REC-2007", "REC-2009")
DEV_CASE_IDS = tuple(
    case_id for case_id in (path.name for path in active_case_directories(DATASET_ROOT))
    if case_id not in HOLDOUT_CASE_IDS
)
EVALUATOR_ONLY_FILENAMES = {"ground_truth.json"}


@dataclass(frozen=True)
class CaseEvaluation:
    case_id: str
    split: str
    document_count: int
    invoice_principal_match: bool
    citation_total: int
    citation_valid: int
    unsupported_claims: int


@dataclass(frozen=True)
class BenchmarkReport:
    agent: str
    dev_case_ids: tuple[str, ...]
    holdout_case_ids: tuple[str, ...]
    cases: tuple[CaseEvaluation, ...]
    invoice_principal_accuracy: float
    citation_accuracy: float
    unsupported_claim_rate: float


def case_document_paths(case_id: str) -> list[Path]:
    """Return only raw evidence; answer-key files are deliberately excluded."""
    case_dir = DATASET_ROOT / case_id
    return sorted(
        path for path in case_dir.rglob("*")
        if path.is_file() and path.name.lower() not in EVALUATOR_ONLY_FILENAMES
    )


def _normalise(value: str) -> str:
    return " ".join(value.casefold().split())


def _parse_amount(value: str) -> Decimal | None:
    cleaned = re.sub(r"[^0-9,.-]", "", value)
    if not cleaned:
        return None
    if cleaned.count(",") and cleaned.count(".") <= 1:
        cleaned = cleaned.replace(",", "")
    try:
        return Decimal(cleaned)
    except InvalidOperation:
        return None


def _citation_is_verbatim(finding: DocumentFinding, document_by_name: dict[str, Path]) -> tuple[int, int]:
    valid = 0
    for citation in finding.evidence:
        source = document_by_name.get(citation.document_name)
        if source is None:
            continue
        raw_text = source.read_text(encoding="utf-8", errors="replace")
        if _normalise(citation.extracted_text) in _normalise(raw_text):
            valid += 1
    return valid, len(finding.evidence)


def evaluate_case(case_id: str, agent: DocumentIntelligenceAgent | None = None) -> CaseEvaluation:
    agent = agent or DocumentIntelligenceAgent()
    paths = case_document_paths(case_id)
    result = agent.analyze_many(case_id, paths)

    # Private evaluation boundary: no ground-truth data was available above.
    ground_truth = json.loads((DATASET_ROOT / case_id / "ground_truth.json").read_text(encoding="utf-8"))
    expected_amount = Decimal(str(ground_truth["invoice_amount"]))
    invoice_finding = next((finding for finding in result.findings if finding.document_name.startswith("invoice.")), None)
    actual_amount = None
    if invoice_finding:
        principal_field = next((field for field in invoice_finding.fields if field.name == "base_amount"), None)
        principal_field = principal_field or next(
            (field for field in invoice_finding.fields if field.name == "total_amount"), None
        )
        actual_amount = _parse_amount(principal_field.value) if principal_field else None
    document_by_name = {path.name: path for path in paths}
    citation_valid = citation_total = 0
    for finding in result.findings:
        valid, total = _citation_is_verbatim(finding, document_by_name)
        citation_valid += valid
        citation_total += total
    return CaseEvaluation(
        case_id=case_id,
        split="holdout" if case_id in HOLDOUT_CASE_IDS else "dev",
        document_count=len(paths),
        invoice_principal_match=actual_amount == expected_amount,
        citation_total=citation_total,
        citation_valid=citation_valid,
        unsupported_claims=citation_total - citation_valid,
    )


def run_document_benchmark(output_path: Path | None = None) -> BenchmarkReport:
    evaluations = tuple(evaluate_case(case_id) for case_id in (*DEV_CASE_IDS, *HOLDOUT_CASE_IDS))
    citation_total = sum(item.citation_total for item in evaluations)
    citation_valid = sum(item.citation_valid for item in evaluations)
    invoice_matches = sum(item.invoice_principal_match for item in evaluations)
    report = BenchmarkReport(
        agent="Document Intelligence Agent",
        dev_case_ids=DEV_CASE_IDS,
        holdout_case_ids=HOLDOUT_CASE_IDS,
        cases=evaluations,
        invoice_principal_accuracy=invoice_matches / len(evaluations) if evaluations else 0.0,
        citation_accuracy=citation_valid / citation_total if citation_total else 0.0,
        unsupported_claim_rate=(citation_total - citation_valid) / citation_total if citation_total else 0.0,
    )
    if output_path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(asdict(report), indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    artifact = PROJECT_ROOT / "artifacts" / "evaluations" / "document" / "benchmark.json"
    report = run_document_benchmark(artifact)
    print(json.dumps(asdict(report), indent=2))
