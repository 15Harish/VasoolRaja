"""Private, post-output benchmark for the Contract Intelligence Agent."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

from agents.contract_intelligence import ContractIntelligenceAgent
from contract_processing.loader import contract_paths
from schemas.contract_intelligence import ContractFinding, ContractRuleCategory, ContractRuleStatus


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATASET_ROOT = PROJECT_ROOT / "demo_data" / "source" / "RecoverOS_Dataset" / "cases"
HOLDOUT_CASE_IDS = ("REC-2007", "REC-2009")
DEV_CASE_IDS = tuple(
    case_id
    for case_id in sorted(path.name for path in DATASET_ROOT.iterdir() if path.is_dir())
    if case_id not in HOLDOUT_CASE_IDS
)

# Curated evaluator-only clause labels; production code cannot import this module.
EXPECTED_RULES = {
    "REC-2001": {
        ContractRuleCategory.PAYMENT_TERMS,
        ContractRuleCategory.LATE_DELIVERY_CONDITIONS,
        ContractRuleCategory.PENALTIES,
        ContractRuleCategory.QUALITY_ACCEPTANCE,
        ContractRuleCategory.DISPUTE_WINDOW,
        ContractRuleCategory.ARBITRATION_RECOVERY,
        ContractRuleCategory.CONTRACT_VALIDITY,
    },
    "REC-2002": {ContractRuleCategory.PAYMENT_TERMS, ContractRuleCategory.DISPUTE_WINDOW},
    "REC-2003": {
        ContractRuleCategory.PAYMENT_TERMS,
        ContractRuleCategory.LATE_DELIVERY_CONDITIONS,
        ContractRuleCategory.PENALTIES,
        ContractRuleCategory.DEDUCTIONS,
    },
    "REC-2004": {
        ContractRuleCategory.PAYMENT_TERMS,
        ContractRuleCategory.LATE_DELIVERY_CONDITIONS,
        ContractRuleCategory.PENALTIES,
    },
    "REC-2005": {ContractRuleCategory.PAYMENT_TERMS},
    "REC-2006": {
        ContractRuleCategory.DEDUCTIONS,
        ContractRuleCategory.QUALITY_ACCEPTANCE,
        ContractRuleCategory.CREDIT_NOTE_CONDITIONS,
    },
    "REC-2007": {
        ContractRuleCategory.LATE_DELIVERY_CONDITIONS,
        ContractRuleCategory.PENALTIES,
        ContractRuleCategory.DEDUCTIONS,
    },
    "REC-2008": {ContractRuleCategory.PAYMENT_TERMS},
    "REC-2009": set(),
    "REC-2010": {ContractRuleCategory.CREDIT_NOTE_CONDITIONS, ContractRuleCategory.CONTRACT_VALIDITY},
}


@dataclass(frozen=True)
class ContractCaseEvaluation:
    case_id: str
    split: str
    expected_clause_count: int
    retrieved_clause_count: int
    interpretation_checks: int
    interpretation_matches: int
    scenario_match: bool
    missing_contract_match: bool
    citation_total: int
    citation_valid: int


@dataclass(frozen=True)
class ContractBenchmarkReport:
    agent: str
    dev_case_ids: tuple[str, ...]
    holdout_case_ids: tuple[str, ...]
    cases: tuple[ContractCaseEvaluation, ...]
    clause_retrieval_accuracy: float
    rule_interpretation_accuracy: float
    scenario_accuracy: float
    missing_contract_accuracy: float
    citation_accuracy: float
    unsupported_claim_rate: float


def _normalise(value: str) -> str:
    return " ".join(value.casefold().split())


def _citation_score(finding: ContractFinding, case_dir: Path) -> tuple[int, int]:
    sources = {path.name: path for path in contract_paths(case_dir)}
    valid = 0
    for citation in finding.evidence:
        source = sources.get(citation.document_name)
        if source and _normalise(citation.extracted_text) in _normalise(
            source.read_text(encoding="utf-8", errors="replace")
        ):
            valid += 1
    return valid, len(finding.evidence)


def _scenario_match(finding: ContractFinding, labels: set[str]) -> bool:
    rules = {item.category: item for item in finding.rules}

    def supported(category: ContractRuleCategory, phrase: str | None = None) -> bool:
        item = rules[category]
        if item.status != ContractRuleStatus.SUPPORTED:
            return False
        if phrase is None:
            return True
        quotes = " ".join(
            evidence.extracted_text
            for evidence in finding.evidence
            if evidence.evidence_id in item.evidence_ids
        ).casefold()
        return phrase.casefold() in quotes

    checks: list[bool] = []
    if "VALID_DEDUCTION" in labels:
        checks.append(supported(ContractRuleCategory.PENALTIES, "per week"))
    if "INVALID_DEDUCTION" in labels:
        checks.append(supported(ContractRuleCategory.DEDUCTIONS))
    if "CONTRACT_EXPIRY" in labels:
        checks.append(supported(ContractRuleCategory.CONTRACT_VALIDITY, "validity period"))
    if "PAYMENT_TERM_MISMATCH" in labels:
        checks.append(rules[ContractRuleCategory.PAYMENT_TERMS].status == ContractRuleStatus.NOT_FOUND)
    if "UNSUPPORTED_CREDIT_NOTE" in labels:
        checks.append(supported(ContractRuleCategory.CREDIT_NOTE_CONDITIONS, "approval"))
    if "LATE_DELIVERY" in labels:
        checks.append(supported(ContractRuleCategory.LATE_DELIVERY_CONDITIONS))
    if "DAMAGED_GOODS" in labels or "QUALITY_DISPUTE" in labels:
        checks.append(supported(ContractRuleCategory.QUALITY_ACCEPTANCE))
    return all(checks)


def evaluate_case(case_id: str, agent: ContractIntelligenceAgent | None = None) -> ContractCaseEvaluation:
    case_dir = DATASET_ROOT / case_id
    finding = (agent or ContractIntelligenceAgent()).analyze_paths(case_id, contract_paths(case_dir))

    # Private boundary: raw-only output is complete before the answer key is opened.
    ground_truth = json.loads((case_dir / "ground_truth.json").read_text(encoding="utf-8"))
    labels = {str(ground_truth.get("primary_category", "")), *map(str, ground_truth.get("secondary_categories", []))}
    expected = EXPECTED_RULES[case_id]
    actual_rules = {item.category: item for item in finding.rules}
    retrieved = sum(actual_rules[category].status != ContractRuleStatus.NOT_FOUND for category in expected)
    interpretation_matches = sum(
        actual_rules[category].status == ContractRuleStatus.SUPPORTED
        and bool(actual_rules[category].evidence_ids)
        for category in expected
    )
    citation_valid, citation_total = _citation_score(finding, case_dir)
    expects_missing = not contract_paths(case_dir)
    return ContractCaseEvaluation(
        case_id=case_id,
        split="holdout" if case_id in HOLDOUT_CASE_IDS else "dev",
        expected_clause_count=len(expected),
        retrieved_clause_count=retrieved,
        interpretation_checks=len(expected),
        interpretation_matches=interpretation_matches,
        scenario_match=_scenario_match(finding, labels),
        missing_contract_match=(finding.analysis_status == "missing_contract") == expects_missing,
        citation_total=citation_total,
        citation_valid=citation_valid,
    )


def run_contract_benchmark(output_path: Path | None = None) -> ContractBenchmarkReport:
    evaluations = tuple(evaluate_case(case_id) for case_id in (*DEV_CASE_IDS, *HOLDOUT_CASE_IDS))
    expected_clauses = sum(item.expected_clause_count for item in evaluations)
    retrieved_clauses = sum(item.retrieved_clause_count for item in evaluations)
    interpretation_checks = sum(item.interpretation_checks for item in evaluations)
    interpretation_matches = sum(item.interpretation_matches for item in evaluations)
    citation_total = sum(item.citation_total for item in evaluations)
    citation_valid = sum(item.citation_valid for item in evaluations)
    missing_cases = [item for item in evaluations if item.case_id == "REC-2009"]
    report = ContractBenchmarkReport(
        agent="Contract Intelligence Agent",
        dev_case_ids=DEV_CASE_IDS,
        holdout_case_ids=HOLDOUT_CASE_IDS,
        cases=evaluations,
        clause_retrieval_accuracy=retrieved_clauses / expected_clauses,
        rule_interpretation_accuracy=interpretation_matches / interpretation_checks,
        scenario_accuracy=sum(item.scenario_match for item in evaluations) / len(evaluations),
        missing_contract_accuracy=sum(item.missing_contract_match for item in missing_cases) / len(missing_cases),
        citation_accuracy=citation_valid / citation_total,
        unsupported_claim_rate=(citation_total - citation_valid) / citation_total,
    )
    if output_path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(asdict(report), indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    artifact = PROJECT_ROOT / "artifacts" / "evaluations" / "contract" / "benchmark.json"
    print(json.dumps(asdict(run_contract_benchmark(artifact)), indent=2))

