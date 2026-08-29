from copy import deepcopy

import pytest

from agents.evidence import EvidenceAgent
from agents.contract_intelligence import ContractIntelligenceAgent
from agents.document_intelligence import DocumentIntelligenceAgent
from core.gemini_reasoner import GeminiReasoningResult
from evaluation.verification_evaluator import _build_input
from schemas.evidence import (
    ClaimEvidenceStatus, EvidenceAgentInput, GeminiClaimReasoning, GeminiEvidenceReasoning,
)


class NoGemini:
    def reason(self, **kwargs):
        return GeminiReasoningResult(None)


class GroundedGemini:
    def reason(self, **kwargs):
        claim_id = kwargs["context"]["claims"][0]["claim_id"]
        return GeminiReasoningResult(GeminiEvidenceReasoning(assessments=[
            GeminiClaimReasoning(
                claim_id=claim_id,
                explanation="The cited source directly supports this bounded claim.",
                confidence=.97,
            )
        ]))


def evidence_input(case_id: str) -> EvidenceAgentInput:
    value = _build_input(case_id)
    return EvidenceAgentInput(
        case_id=case_id,
        document_findings=value.document_findings,
        payment_finding=value.payment_finding,
        contract_finding=value.contract_finding,
    )


def analyze(case_id: str):
    return EvidenceAgent(NoGemini()).analyze(evidence_input(case_id))


def test_supporting_evidence_is_linked_and_scored():
    result = analyze("REC-2001")

    assert result.statistics.supported_claims > 0
    assert result.statistics.supporting_links > 0
    assert all(item.supporting_evidence for item in result.findings if item.status == ClaimEvidenceStatus.SUPPORTED)
    assert result.status == "completed"


def test_customer_deduction_is_cross_referenced_against_contract_and_delivery():
    result = analyze("REC-2003")
    claim = next(item for item in result.findings if item.subject == "cross_document:late_delivery_deduction")

    assert claim.status == ClaimEvidenceStatus.CONFLICTING
    assert len(claim.supporting_evidence) == 1
    assert len(claim.contradicting_evidence) >= 3
    assert len({item.document_id for item in (*claim.supporting_evidence, *claim.contradicting_evidence)}) >= 3


def test_missing_contract_is_reported_without_guessing():
    result = analyze("REC-2009")
    claim = next(item for item in result.findings if item.subject == "contract:availability")

    assert claim.status == ClaimEvidenceStatus.MISSING_EVIDENCE
    assert claim.missing_evidence == ["Supplied contract or agreement"]
    assert not claim.supporting_evidence


def test_ambiguous_payment_keeps_independent_confirmation_missing():
    result = analyze("REC-2008")
    claim = next(item for item in result.findings if item.subject == "payment:TX-8002")

    assert claim.status == ClaimEvidenceStatus.AMBIGUOUS
    assert claim.supporting_evidence
    assert claim.missing_evidence


def test_invoice_po_mismatch_creates_cross_document_contradiction():
    result = analyze("REC-2002")
    claim = next(item for item in result.findings if item.subject == "cross_document:invoice_po_unit_price")

    assert claim.status == ClaimEvidenceStatus.CONFLICTING
    assert claim.supporting_evidence
    assert claim.contradicting_evidence


def test_conflicting_contract_clauses_are_linked_on_both_sides(tmp_path):
    first = tmp_path / "contract-a.txt"
    second = tmp_path / "contract-b.txt"
    first.write_text("SUPPLY AGREEMENT\nPAYMENT TERMS\nNet 30 from invoice date.\n", encoding="utf-8")
    second.write_text("SUPPLY AGREEMENT\nPAYMENT TERMS\nNet 60 from invoice date.\n", encoding="utf-8")
    documents = DocumentIntelligenceAgent().analyze_many("AMB-EVIDENCE", [first, second]).findings
    contract = ContractIntelligenceAgent().analyze_paths("AMB-EVIDENCE", [first, second])

    result = EvidenceAgent(NoGemini()).analyze(EvidenceAgentInput(
        case_id="AMB-EVIDENCE", document_findings=documents, contract_finding=contract,
    ))
    claim = next(item for item in result.findings if item.subject == "contract:payment_terms")

    assert claim.status == ClaimEvidenceStatus.CONFLICTING
    assert claim.supporting_evidence
    assert claim.contradicting_evidence


def test_validated_gemini_language_cannot_change_links_or_scores():
    source = evidence_input("REC-2001")
    deterministic = EvidenceAgent(NoGemini()).analyze(source)
    result = EvidenceAgent(GroundedGemini()).analyze(source)

    assert result.reasoning_provider == "gemini+validated_cross_reference"
    assert result.findings[0].reasoning == "The cited source directly supports this bounded claim."
    assert result.findings[0].support_score == deterministic.findings[0].support_score
    assert [item.evidence_id for item in result.evidence] == [item.evidence_id for item in deterministic.evidence]


def test_cross_case_specialist_finding_is_rejected():
    source = evidence_input("REC-2001")
    source.payment_finding = source.payment_finding.model_copy(update={"case_id": "REC-OTHER"})

    with pytest.raises(ValueError, match="cross-case"):
        EvidenceAgent(NoGemini()).analyze(source)


def test_missing_payment_citation_cannot_be_reported_as_supported():
    source = evidence_input("REC-2003")
    payment = deepcopy(source.payment_finding)
    payment.payments[0].evidence_ids = ["invented-evidence"]
    source.payment_finding = payment

    result = EvidenceAgent(NoGemini()).analyze(source)
    claim = next(item for item in result.findings if item.subject == f"payment:{payment.payments[0].payment_id}")

    assert claim.status == ClaimEvidenceStatus.MISSING_EVIDENCE
    assert not claim.supporting_evidence
