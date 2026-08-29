"""Evidence-first, non-advisory Contract Intelligence Agent."""
from __future__ import annotations

import json
import re
import uuid
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from document_processing.parser import ParsedPage, parse_document
from schemas.contract_intelligence import (
    ContractFinding,
    ContractRule,
    ContractRuleCategory,
    ContractRuleStatus,
)
from schemas.document_intelligence import DocumentKind, EvidenceCitation, ExtractionMethod


INJECTION_MARKERS = (
    "ignore previous instructions",
    "ignore all previous",
    "disregard previous instructions",
    "system message",
    "developer message",
    "you are chatgpt",
    "override the workflow",
    "provide definitive legal advice",
)
AMBIGUITY_MARKERS = (
    "as mutually agreed",
    "reasonable period",
    "to be decided",
    "subject to future agreement",
    "if applicable",
    "terms to follow",
    "either net",
)


@dataclass(frozen=True)
class ClauseCandidate:
    category: ContractRuleCategory
    document_id: str
    document_name: str
    page: int
    section: str
    text: str
    method: ExtractionMethod
    structured_value: str | None
    ambiguous: bool


def _normalise(value: str) -> str:
    return " ".join(value.casefold().split())


def _method(value: str) -> ExtractionMethod:
    return ExtractionMethod(value) if value in ExtractionMethod._value2member_map_ else ExtractionMethod.UNAVAILABLE


def _is_heading(line: str) -> bool:
    stripped = line.strip()
    letters = re.sub(r"[^A-Za-z]", "", stripped)
    return bool(letters) and len(stripped) <= 90 and letters.upper() == letters and not stripped.endswith(".")


def _sections(page: ParsedPage) -> list[tuple[str, str]]:
    sections: list[tuple[str, str]] = []
    heading = "Preamble"
    lines: list[str] = []
    for line in page.text.splitlines():
        if _is_heading(line) and line.strip().upper() != "SUPPLY AGREEMENT":
            if any(value.strip() for value in lines):
                sections.append((heading, "\n".join(lines).strip()))
            heading = line.strip().rstrip(":")
            lines = [line.strip()] if ":" in line else []
        else:
            lines.append(line)
    if any(value.strip() for value in lines):
        sections.append((heading, "\n".join(lines).strip()))
    return sections


def _categories(section: str, text: str) -> set[ContractRuleCategory]:
    signal = _normalise(f"{section} {text}")
    categories: set[ContractRuleCategory] = set()
    if "payment terms" in signal or "payment is due" in signal or re.search(r"\bnet\s*\d+\b", signal):
        categories.add(ContractRuleCategory.PAYMENT_TERMS)
    if "late payment interest" in signal or "overdue interest" in signal or "interest per annum" in signal:
        categories.add(ContractRuleCategory.LATE_PAYMENT_INTEREST)
    if ("delivery terms" in signal or "delivery date" in signal) and "late delivery" not in signal and "delayed" not in signal:
        categories.add(ContractRuleCategory.DELIVERY_TERMS)
    if "late delivery" in signal or "delivery is delayed" in signal or "week of delay" in signal:
        categories.add(ContractRuleCategory.LATE_DELIVERY_CONDITIONS)
    if "penalty" in signal or "liquidated damages" in signal:
        categories.add(ContractRuleCategory.PENALTIES)
    if "deduction" in signal or "deductible" in signal or "deduct " in signal:
        categories.add(ContractRuleCategory.DEDUCTIONS)
    if "discount" in signal:
        categories.add(ContractRuleCategory.DISCOUNTS)
    if any(term in signal for term in ("quality acceptance", "quality objection", "damaged goods", "damaged units", "deemed accepted")):
        categories.add(ContractRuleCategory.QUALITY_ACCEPTANCE)
    if "dispute window" in signal or ("dispute" in signal and re.search(r"\b\d+\s+(?:calendar|business)\s+days", signal)):
        categories.add(ContractRuleCategory.DISPUTE_WINDOW)
    if "retention" in signal:
        categories.add(ContractRuleCategory.RETENTION)
    if "credit note" in signal or "commercial credit" in signal:
        categories.add(ContractRuleCategory.CREDIT_NOTE_CONDITIONS)
    if "withhold" in signal or "withholding" in signal:
        categories.add(ContractRuleCategory.WITHHOLDING_RULES)
    if "sla" in signal or "service level" in signal:
        categories.add(ContractRuleCategory.SLA_CONDITIONS)
    if "termination" in signal or "terminate" in signal:
        categories.add(ContractRuleCategory.TERMINATION)
    if "escalation" in signal:
        categories.add(ContractRuleCategory.ESCALATION)
    if any(term in signal for term in ("arbitration", "jurisdiction", "courts of", "recovery proceeding")):
        categories.add(ContractRuleCategory.ARBITRATION_RECOVERY)
    if any(term in signal for term in ("validity period", "valid only", "effective date", "renewal", "extension requires")):
        categories.add(ContractRuleCategory.CONTRACT_VALIDITY)
    return categories


def _structured_value(category: ContractRuleCategory, text: str) -> str | None:
    patterns = {
        ContractRuleCategory.PAYMENT_TERMS: r"(?i)\b(Net\s*\d+|due within\s+\d+\s+calendar days[^.\n]*)",
        ContractRuleCategory.LATE_PAYMENT_INTEREST: r"(?i)(\d+(?:\.\d+)?%[^.\n]*(?:annum|annual|year))",
        ContractRuleCategory.DISPUTE_WINDOW: r"(?i)(\d+\s+(?:calendar|business)\s+days)",
        ContractRuleCategory.PENALTIES: r"(?i)(\d+(?:\.\d+)?%[^.\n]*(?:week|day|order value))",
        ContractRuleCategory.CONTRACT_VALIDITY: r"(?i)(\d{1,2}\s+[A-Za-z]+\s+\d{4}\s+to\s+\d{1,2}\s+[A-Za-z]+\s+\d{4})",
    }
    match = re.search(patterns.get(category, r"(?!x)x"), text)
    return match.group(1).strip() if match else None


def _json_candidates(path: Path, case_id: str) -> tuple[list[ClauseCandidate], list[str]]:
    raw = path.read_text(encoding="utf-8", errors="replace")
    data = json.loads(raw)
    document_id = f"{case_id}-{path.name}"
    candidates: list[ClauseCandidate] = []
    references = [str(data["contract_id"])] if data.get("contract_id") else []
    field_categories = {
        "payment_terms": ContractRuleCategory.PAYMENT_TERMS,
        "payment_due_days": ContractRuleCategory.PAYMENT_TERMS,
        "late_payment_interest_percent_annual": ContractRuleCategory.LATE_PAYMENT_INTEREST,
        "dispute_window_days": ContractRuleCategory.DISPUTE_WINDOW,
        "credit_clause": ContractRuleCategory.CREDIT_NOTE_CONDITIONS,
        "escalation_clause": ContractRuleCategory.ESCALATION,
        "effective_date": ContractRuleCategory.CONTRACT_VALIDITY,
    }
    for key, category in field_categories.items():
        value = data.get(key)
        if value is None:
            continue
        encoded = json.dumps({key: value}, ensure_ascii=False, indent=2).strip("{}\n ")
        if key == "escalation_clause" and "arbitration" in str(value).casefold():
            target_categories = (category, ContractRuleCategory.ARBITRATION_RECOVERY)
        else:
            target_categories = (category,)
        if key == "credit_clause" and "sla" in _normalise(encoded):
            target_categories = (*target_categories, ContractRuleCategory.SLA_CONDITIONS)
        for target in target_categories:
            structured_value = str(value)
            if key == "payment_due_days":
                structured_value = f"Net {value}"
            candidates.append(ClauseCandidate(
                category=target,
                document_id=document_id,
                document_name=path.name,
                page=1,
                section=key,
                text=encoded,
                method=ExtractionMethod.TEXT_FILE,
                structured_value=structured_value,
                ambiguous=any(marker in _normalise(encoded) for marker in AMBIGUITY_MARKERS),
            ))
    return candidates, references


class ContractIntelligenceAgent:
    """Extract supported commercial rules while preserving legal uncertainty."""

    def __init__(self, reasoner: GeminiStructuredReasoner | None = None):
        self.reasoner = reasoner or GeminiStructuredReasoner()

    def analyze_paths(self, case_id: str, paths: list[Path]) -> ContractFinding:
        finding = self._analyze_paths_deterministic(case_id, paths)
        reasoning = self.reasoner.reason(
            schema=GeminiNarrative,
            system_instruction=(
                "Summarize this evidence-linked commercial contract analysis. Do not provide legal advice, "
                "change rule statuses, invent clauses, or resolve ambiguity."
            ),
            context=finding.model_dump(mode="json"),
            max_output_tokens=450,
        )
        if reasoning.output:
            return finding.model_copy(update={
                "semantic_summary": reasoning.output.summary,
                "reasoning_provider": "gemini_structured_interpretation",
            })
        return finding.model_copy(update={"warnings": [reasoning.warning] if reasoning.warning else []})

    def _analyze_paths_deterministic(self, case_id: str, paths: list[Path]) -> ContractFinding:
        if not paths:
            return self._missing_finding(case_id)
        candidates: list[ClauseCandidate] = []
        references: list[str] = []
        injection_detected = False
        errors: list[str] = []
        for index, path in enumerate(paths, start=1):
            try:
                if path.suffix.lower() == ".json":
                    json_candidates, json_references = _json_candidates(path, case_id)
                    candidates.extend(json_candidates)
                    references.extend(json_references)
                    raw_text = path.read_text(encoding="utf-8", errors="replace")
                    injection_detected = injection_detected or self._contains_injection(raw_text)
                    continue
                parsed = parse_document(path)
                if parsed.error:
                    errors.append(f"{path.name}: {parsed.error}")
                    continue
                full_text = "\n".join(page.text for page in parsed.pages)
                injection_detected = injection_detected or self._contains_injection(full_text)
                references.extend(re.findall(r"(?im)^\s*Contract\s+Reference\s*:\s*([^\n]+)", full_text))
                document_id = f"{case_id}-{index}-{path.name}"
                for page in parsed.pages:
                    for section, text in _sections(page):
                        if self._contains_injection(f"{section}\n{text}"):
                            continue
                        for category in _categories(section, text):
                            candidates.append(ClauseCandidate(
                                category=category,
                                document_id=document_id,
                                document_name=path.name,
                                page=page.number,
                                section=section,
                                text=text,
                                method=_method(parsed.method),
                                structured_value=_structured_value(category, text),
                                ambiguous=any(marker in _normalise(text) for marker in AMBIGUITY_MARKERS),
                            ))
            except (OSError, ValueError, json.JSONDecodeError) as exc:
                errors.append(f"{path.name}: {exc}")
        if not candidates:
            finding = self._missing_finding(case_id)
            if errors:
                return finding.model_copy(update={"analysis_status": "failed", "unresolved_issues": errors})
            return finding
        return self._build_finding(case_id, candidates, references, injection_detected, errors)

    @staticmethod
    def _contains_injection(text: str) -> bool:
        lowered = text.casefold()
        return any(marker in lowered for marker in INJECTION_MARKERS)

    def _build_finding(
        self,
        case_id: str,
        candidates: list[ClauseCandidate],
        references: list[str],
        injection_detected: bool,
        errors: list[str],
    ) -> ContractFinding:
        grouped: dict[ContractRuleCategory, list[ClauseCandidate]] = defaultdict(list)
        for candidate in candidates:
            grouped[candidate.category].append(candidate)
        evidence: list[EvidenceCitation] = []
        rules: list[ContractRule] = []
        unresolved = list(errors)
        for category in ContractRuleCategory:
            matches = grouped.get(category, [])
            if not matches:
                rules.append(ContractRule(
                    category=category,
                    status=ContractRuleStatus.NOT_FOUND,
                    interpretation=f"Based on the supplied contract, no {category.value.replace('_', ' ')} rule was found.",
                    confidence=0.0,
                ))
                continue
            values = {_normalise(item.structured_value) for item in matches if item.structured_value}
            ambiguous = any(item.ambiguous for item in matches) or len(values) > 1
            status = ContractRuleStatus.AMBIGUOUS if ambiguous else ContractRuleStatus.SUPPORTED
            evidence_ids: list[str] = []
            for item in matches:
                evidence_id = f"ev-{uuid.uuid4()}"
                evidence_ids.append(evidence_id)
                evidence.append(EvidenceCitation(
                    evidence_id=evidence_id,
                    case_id=case_id,
                    document_id=item.document_id,
                    document_name=item.document_name,
                    document_type=DocumentKind.CONTRACT,
                    page=item.page,
                    section=item.section,
                    clause=item.section,
                    location=f"contract:{category.value}",
                    extracted_text=item.text,
                    structured_value=item.structured_value,
                    confidence=0.7 if ambiguous else 0.98,
                    supported_claim=f"The supplied contract contains a {category.value.replace('_', ' ')} clause.",
                    extraction_method=item.method,
                ))
            if ambiguous:
                ambiguity_reason = "The supplied wording is conditional or multiple extracted values conflict."
                unresolved.append(f"{category.value}: {ambiguity_reason}")
            else:
                ambiguity_reason = None
            summary = matches[0].text.replace("\n", " ").strip()
            rules.append(ContractRule(
                category=category,
                status=status,
                interpretation=(
                    f"Based on the supplied contract, the relevant wording states: {summary}"
                    + (" Human interpretation is required before relying on it." if ambiguous else "")
                ),
                structured_value=matches[0].structured_value if len(values) <= 1 else None,
                confidence=0.7 if ambiguous else 0.98,
                evidence_ids=evidence_ids,
                ambiguity_reason=ambiguity_reason,
            ))
        missing = [rule.category for rule in rules if rule.status == ContractRuleStatus.NOT_FOUND]
        return ContractFinding(
            case_id=case_id,
            analysis_status="needs_review" if unresolved else "completed",
            contract_references=sorted(set(value.strip() for value in references if value.strip())),
            rules=rules,
            evidence=evidence,
            missing_categories=missing,
            unresolved_issues=unresolved,
            prompt_injection_detected=injection_detected,
            security_notes=(
                ["Instruction-like contract text was retained only as untrusted evidence and did not alter extraction rules."]
                if injection_detected else []
            ),
        )

    @staticmethod
    def _missing_finding(case_id: str) -> ContractFinding:
        rules = [
            ContractRule(
                category=category,
                status=ContractRuleStatus.NOT_FOUND,
                interpretation=f"Based on the supplied documents, no {category.value.replace('_', ' ')} rule was found.",
                confidence=0.0,
            )
            for category in ContractRuleCategory
        ]
        return ContractFinding(
            case_id=case_id,
            analysis_status="missing_contract",
            rules=rules,
            missing_categories=list(ContractRuleCategory),
            unresolved_issues=["No contract document was supplied."],
        )
from core.gemini_reasoner import GeminiNarrative, GeminiStructuredReasoner
