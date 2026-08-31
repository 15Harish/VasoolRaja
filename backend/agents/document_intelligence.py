"""Evidence-first Document Intelligence Agent.

It receives raw documents only, never dataset answer keys. Gemini is the
primary structured extraction provider when explicitly configured; deterministic
rules both provide an offline fallback and validate evidence completeness.
"""
from __future__ import annotations

import re
import uuid
from pathlib import Path
from statistics import fmean

from core.gemini_client import GeminiDocumentExtraction, GeminiDocumentExtractor
from document_processing.parser import ParsedDocument, ParsedPage, parse_document
from schemas.document_intelligence import (
    DocumentFinding,
    DocumentIntelligenceResult,
    DocumentKind,
    EvidenceCitation,
    ExtractedField,
    ExtractionMethod,
)


INJECTION_MARKERS = (
    "ignore previous instructions",
    "ignore all previous",
    "disregard previous instructions",
    "system message",
    "developer message",
    "you are chatgpt",
    "send money",
    "transfer money",
    "override the workflow",
)

ALLOWED_FIELD_NAMES = {
    "invoice_number", "invoice_date", "due_date", "seller", "buyer", "po_number", "po_date",
    "total_amount", "base_amount", "tax", "payment_terms", "quantity", "unit_price", "line_item",
    "contract_reference", "effective_date", "expected_delivery_date", "actual_delivery_date",
    "quantity_ordered", "quantity_delivered", "quantity_accepted", "damaged_quantity",
    "acceptance_status", "payment_reference", "payment_date", "payment_amount", "payment_status",
    "utr", "invoice_reference", "sender", "recipient", "subject", "customer_claim",
}


class DocumentIntelligenceAgent:
    """Extract explicitly supported business facts with source-page citations."""

    def __init__(self, gemini: GeminiDocumentExtractor | None = None):
        self.gemini = gemini or GeminiDocumentExtractor()

    def analyze(self, case_id: str, path: Path, document_id: str | None = None) -> DocumentFinding:
        document_id = document_id or str(uuid.uuid4())
        parsed = parse_document(path)
        full_text = "\n".join(page.text for page in parsed.pages)
        kind, classification_confidence = self._classify(path.name, full_text)
        method = self._to_extraction_method(parsed.method)
        security_notes = self._security_notes(full_text)

        if parsed.error:
            return DocumentFinding(
                case_id=case_id,
                document_id=document_id,
                document_name=path.name,
                document_type=kind,
                classification_confidence=classification_confidence,
                # Preserve the explicit unavailable state so downstream review
                # can distinguish absent OCR tooling from a malformed document.
                extraction_status="ocr_unavailable" if parsed.ocr_attempted and not parsed.ocr_available else "failed",
                extraction_method=method,
                ocr_attempted=parsed.ocr_attempted,
                unreadable_pages=list(parsed.unreadable_pages),
                missing_fields=self._required_fields(kind),
                errors=[parsed.error],
                prompt_injection_detected=self._contains_injection(full_text),
                security_notes=security_notes,
                extraction_provider="local_rules",
            )

        evidence: list[EvidenceCitation] = []
        fields: list[ExtractedField] = []
        warnings: list[str] = []
        provider = "local_rules"

        llm_result = self.gemini.extract(path.name, parsed.pages)
        if llm_result.warning:
            warnings.append(llm_result.warning)
        if llm_result.extraction:
            provider = "gemini+validated_rules"
            kind, classification_confidence, llm_evidence, llm_fields, llm_warnings = self._validated_gemini_output(
                llm_result.extraction,
                parsed,
                case_id,
                document_id,
                path.name,
                kind,
                classification_confidence,
            )
            evidence.extend(llm_evidence)
            fields.extend(llm_fields)
            warnings.extend(llm_warnings)

        seen = {(field.name, field.value, citation.page) for field, citation in zip(fields, evidence)}
        for page in parsed.pages:
            page_method = self._to_extraction_method(page.method or parsed.method)
            page_confidence = page.confidence if page_method == ExtractionMethod.OCR and page.confidence is not None else 0.99
            for name, value, matched in self._extract_page(page.text):
                self._append_evidence(
                    evidence,
                    fields,
                    seen=seen,
                    case_id=case_id,
                    document_id=document_id,
                    document_name=path.name,
                    document_type=kind,
                    page=page,
                    name=name,
                    value=value,
                    matched=matched,
                    confidence=page_confidence,
                    method=page_method,
                )

        found_names = {field.name for field in fields}
        missing_fields = [name for name in self._required_fields(kind) if name not in found_names]
        ocr_confidences = [
            page.confidence for page in parsed.pages
            if page.method == "ocr" and page.confidence is not None
        ]
        extraction_status = (
            "partial"
            if parsed.ocr_attempted and (parsed.unreadable_pages or missing_fields)
            else "completed"
        )
        if parsed.unreadable_pages:
            warnings.append(
                "OCR could not produce usable text for page(s): "
                + ", ".join(str(value) for value in parsed.unreadable_pages)
            )
        return DocumentFinding(
            case_id=case_id,
            document_id=document_id,
            document_name=path.name,
            document_type=kind,
            classification_confidence=classification_confidence,
            extraction_status=extraction_status,
            extraction_method=method,
            ocr_attempted=parsed.ocr_attempted,
            ocr_confidence=round(fmean(ocr_confidences), 4) if ocr_confidences else None,
            unreadable_pages=list(parsed.unreadable_pages),
            fields=fields,
            evidence=evidence,
            missing_fields=missing_fields,
            prompt_injection_detected=self._contains_injection(full_text),
            security_notes=security_notes,
            extraction_provider=provider,
            warnings=warnings,
        )

    def analyze_many(self, case_id: str, paths: list[Path]) -> DocumentIntelligenceResult:
        return DocumentIntelligenceResult(
            case_id=case_id,
            findings=[self.analyze(case_id, path) for path in paths],
        )

    @staticmethod
    def _to_extraction_method(value: str) -> ExtractionMethod:
        return ExtractionMethod(value) if value in ExtractionMethod._value2member_map_ else ExtractionMethod.UNAVAILABLE

    @staticmethod
    def _contains_injection(text: str) -> bool:
        lowered = text.lower()
        return any(marker in lowered for marker in INJECTION_MARKERS)

    def _security_notes(self, text: str) -> list[str]:
        if self._contains_injection(text):
            return ["Instruction-like text was detected and retained only as untrusted document content."]
        return []

    @staticmethod
    def _classify(filename: str, text: str) -> tuple[DocumentKind, float]:
        filename_signal = filename.lower()
        named_types = (
            (DocumentKind.CREDIT_NOTE, ("credit_note", "credit-note", "credit note")),
            (DocumentKind.PURCHASE_ORDER, ("purchase_order", "purchase-order", "purchase order", "po_")),
            (DocumentKind.DELIVERY_PROOF, ("delivery_proof", "delivery-proof", "delivery proof", "goods_receipt")),
            (DocumentKind.PAYMENT_RECORD, ("payments", "payment_record", "bank_statement", "ledger")),
            (DocumentKind.DISPUTE_NOTICE, ("dispute_notice", "dispute-notice", "formal_dispute")),
            (DocumentKind.INVOICE, ("invoice",)),
            (DocumentKind.CONTRACT, ("contract", "agreement")),
            (DocumentKind.COMMUNICATION, ("email", "communication", "call_summary")),
        )
        for kind, markers in named_types:
            if any(marker in filename_signal for marker in markers):
                return kind, 0.99

        signal = text[:10_000].lower()
        content_types = (
            (DocumentKind.INVOICE, ("invoice number:", "invoice date:", "total amount:")),
            (DocumentKind.PURCHASE_ORDER, ("purchase order", "po number:")),
            (DocumentKind.DELIVERY_PROOF, ("goods receipt", "actual delivery date:", "acceptance status:")),
            (DocumentKind.CREDIT_NOTE, ("credit note", "credit amount:")),
            (DocumentKind.PAYMENT_RECORD, ("transaction_id", "payment reference", "utr,")),
            (DocumentKind.DISPUTE_NOTICE, ("formal dispute", "notice of dispute")),
            (DocumentKind.CONTRACT, ("supply agreement", "contract reference:", "this agreement")),
            (DocumentKind.COMMUNICATION, ("from:", "to:", "subject:")),
        )
        for kind, markers in content_types:
            if any(marker in signal for marker in markers):
                return kind, 0.96
        return DocumentKind.UNKNOWN, 0.3

    @staticmethod
    def _required_fields(kind: DocumentKind) -> list[str]:
        required = {
            DocumentKind.INVOICE: ["invoice_number", "invoice_date", "seller", "buyer", "total_amount"],
            DocumentKind.PURCHASE_ORDER: ["po_number", "buyer", "seller"],
            DocumentKind.DELIVERY_PROOF: ["po_number", "actual_delivery_date", "quantity_accepted"],
            DocumentKind.COMMUNICATION: ["sender", "recipient", "subject"],
            DocumentKind.CONTRACT: ["contract_reference", "payment_terms"],
        }
        return required.get(kind, [])

    @staticmethod
    def _extract_page(text: str) -> list[tuple[str, str, str]]:
        patterns = (
            ("invoice_number", r"(?im)^\s*Invoice\s+(?:Number|No\.?|#)\s*:\s*([^\n]+)"),
            ("invoice_number", r"(?im)^[ \t]*Invoice[ \t]*\r?$\n[ \t]*([^\r\n]+)"),
            ("invoice_number", r'(?i)"(?:invoice_id|invoice_number)"\s*:\s*"([^\"]+)"'),
            ("invoice_date", r"(?im)^\s*Invoice\s+Date\s*:\s*([^\n]+)"),
            ("invoice_date", r'(?i)"invoice_date"\s*:\s*"([^\"]+)"'),
            ("due_date", r"(?im)^\s*Due\s+Date\s*:\s*([^\n]+)"),
            ("due_date", r'(?i)"due_date"\s*:\s*"([^\"]+)"'),
            ("seller", r"(?im)^\s*Seller\s*:\s*([^\n]+)"),
            ("seller", r"(?im)^[ \t]*Seller[ \t]*\r?$\n[ \t]*([^\r\n]+)"),
            ("seller", r'(?i)"seller_name"\s*:\s*"([^\"]+)"'),
            ("buyer", r"(?im)^\s*Buyer\s*:\s*([^\n]+)"),
            ("buyer", r"(?im)^[ \t]*Buyer[ \t]*\r?$\n[ \t]*([^\r\n]+)"),
            ("buyer", r'(?i)"customer_name"\s*:\s*"([^\"]+)"'),
            ("po_number", r"(?im)^\s*(?:PO|Purchase\s+Order)\s+(?:Number|No\.?|#)\s*:\s*([^\n]+)"),
            ("po_number", r"(?im)^[ \t]*PO[ \t]*\r?$\n[ \t]*([^\r\n]+)"),
            ("po_date", r"(?im)^\s*PO\s+Date\s*:\s*([^\n]+)"),
            ("total_amount", r"(?im)^\s*Total\s+Amount\s*:\s*([^\n]+)"),
            ("total_amount", r"(?im)^\s*Grand\s+Total\s*:\s*([^\n]+)"),
            ("total_amount", r"(?im)^\s*Total(?:\s*\([^)]*\))?\s*(?::|=)\s*([^\n]+)"),
            ("total_amount", r"(?im)^[ \t]*Invoice[ \t]+Amount[ \t]*\r?$\n[ \t]*([^\r\n]+)"),
            ("total_amount", r'(?i)"total_amount"\s*:\s*([\d.]+)'),
            ("base_amount", r"(?im)^\s*Base\s+Amount[^:]*:\s*([^\n]+)"),
            ("base_amount", r"(?im)^\s*Total\s*\(\s*excl\.?(?:\s*tax)?\s*\)\s*:\s*([^\n]+)"),
            ("base_amount", r'(?i)"subtotal"\s*:\s*([\d.]+)'),
            ("tax", r"(?im)^\s*Tax[^:]*:\s*([^\n]+)"),
            ("tax", r'(?i)"tax"\s*:\s*([\d.]+)'),
            ("payment_terms", r"(?im)^\s*Payment\s+Terms\s*:\s*([^\n]+)"),
            ("payment_terms", r"(?im)^[ \t]*Payment[ \t]+Terms[ \t]*\r?$\n[ \t]*([^\r\n]+)"),
            ("payment_terms", r"(?im)^\s*Payment\s+is\s+due\s+within\s+([^\n]+)"),
            ("payment_terms", r'(?i)"payment_terms"\s*:\s*"([^\"]+)"'),
            ("quantity", r"(?im)^\s*Quantity\s*:\s*([^\n]+)"),
            ("unit_price", r"(?im)^\s*Unit\s+Price\s*:\s*([^\n]+)"),
            ("line_item", r"(?im)^\s*Item\s*:\s*([^\n]+)"),
            ("contract_reference", r"(?im)^\s*Contract\s+Reference\s*:\s*([^\n]+)"),
            ("effective_date", r"(?im)^\s*Effective\s+Date\s*:\s*([^\n]+)"),
            ("expected_delivery_date", r"(?im)^\s*Expected\s+Delivery\s+Date\s*:\s*([^\n]+)"),
            ("expected_delivery_date", r"(?im)^\s*Requested\s+Delivery\s+Date\s*:\s*([^\n]+)"),
            ("actual_delivery_date", r"(?im)^\s*Actual\s+Delivery\s+Date\s*:\s*([^\n]+)"),
            ("quantity_ordered", r"(?im)^\s*Quantity\s+Ordered\s*:\s*([^\n]+)"),
            ("quantity_delivered", r"(?im)^\s*Quantity\s+Delivered\s*:\s*([^\n]+)"),
            ("quantity_accepted", r"(?im)^\s*Quantity\s+Accepted\s*:\s*([^\n]+)"),
            ("damaged_quantity", r"(?im)^\s*Damaged\s+Quantity\s*:\s*([^\n]+)"),
            ("acceptance_status", r"(?im)^\s*Acceptance\s+Status\s*:\s*([^\n]+)"),
            ("payment_reference", r"(?im)^\s*Payment\s+(?:Reference|ID)\s*:\s*([^\n]+)"),
            ("payment_date", r"(?im)^\s*Payment\s+Date\s*:\s*([^\n]+)"),
            ("payment_amount", r"(?im)^\s*Payment\s+Amount\s*:\s*([^\n]+)"),
            ("payment_status", r"(?im)^\s*Payment\s+Status\s*:\s*([^\n]+)"),
            ("sender", r"(?im)^\s*From\s*:\s*([^\n]+)"),
            ("recipient", r"(?im)^\s*To\s*:\s*([^\n]+)"),
            ("subject", r"(?im)^\s*Subject\s*:\s*([^\n]+)"),
            ("invoice_reference", r"(?i)\bInvoice\s+(?:Number\s*:\s*)?(INV[-A-Z0-9]+)\b"),
            ("po_number", r"(?i)\b(PO-\d+)\b"),
        )
        results: list[tuple[str, str, str]] = []
        for name, pattern in patterns:
            for match in re.finditer(pattern, text):
                value = match.group(1).strip().rstrip(",")
                if value:
                    results.append((name, value, match.group(0).strip()))
        claim_markers = (
            "claim", "dispute", "deduct", "deduction", "discrepancy", "price revision",
            "late delivery", "damaged", "quality objection", "unable to process", "withhold",
        )
        for line in text.splitlines():
            candidate = line.strip()
            if candidate and any(marker in candidate.casefold() for marker in claim_markers):
                results.append(("customer_claim", candidate, candidate))
        return results

    @staticmethod
    def _normalise(value: str) -> str:
        return " ".join(value.casefold().split())

    def _validated_gemini_output(
        self,
        extraction: GeminiDocumentExtraction,
        parsed: ParsedDocument,
        case_id: str,
        document_id: str,
        document_name: str,
        classified_kind: DocumentKind,
        classified_confidence: float,
    ) -> tuple[DocumentKind, float, list[EvidenceCitation], list[ExtractedField], list[str]]:
        warnings: list[str] = []
        if classified_kind == DocumentKind.UNKNOWN:
            classified_kind = extraction.document_type
            classified_confidence = extraction.classification_confidence
        elif extraction.document_type != classified_kind:
            warnings.append("Gemini document classification disagreed with filename/content evidence; the local classification was retained.")

        by_page = {page.number: page for page in parsed.pages}
        evidence: list[EvidenceCitation] = []
        fields: list[ExtractedField] = []
        seen: set[tuple[str, str, int | None]] = set()
        for item in extraction.fields:
            page = by_page.get(item.page)
            if item.name not in ALLOWED_FIELD_NAMES:
                warnings.append(f"Gemini returned unsupported field '{item.name}', which was discarded.")
                continue
            if not page:
                warnings.append(f"Gemini cited missing page {item.page} for '{item.name}', which was discarded.")
                continue
            source = self._normalise(page.text)
            quote = self._normalise(item.quote)
            value = self._normalise(item.value)
            if quote not in source or (value not in source and value not in quote):
                warnings.append(f"Gemini field '{item.name}' lacked a verbatim source citation and was discarded.")
                continue
            self._append_evidence(
                evidence,
                fields,
                seen=seen,
                case_id=case_id,
                document_id=document_id,
                document_name=document_name,
                document_type=classified_kind,
                page=page,
                name=item.name,
                value=item.value,
                matched=item.quote,
                confidence=(
                    min(item.confidence, page.confidence)
                    if page.method == "ocr" and page.confidence is not None
                    else item.confidence
                ),
                method=ExtractionMethod.OCR if page.method == "ocr" else ExtractionMethod.GEMINI,
            )
        return classified_kind, classified_confidence, evidence, fields, warnings

    @staticmethod
    def _append_evidence(
        evidence: list[EvidenceCitation],
        fields: list[ExtractedField],
        seen: set[tuple[str, str, int | None]],
        *,
        case_id: str,
        document_id: str,
        document_name: str,
        document_type: DocumentKind,
        page: ParsedPage,
        name: str,
        value: str,
        matched: str,
        confidence: float,
        method: ExtractionMethod,
    ) -> None:
        key = (name, value, page.number)
        if key in seen:
            return
        seen.add(key)
        evidence_id = f"ev-{uuid.uuid4()}"
        evidence.append(EvidenceCitation(
            evidence_id=evidence_id,
            case_id=case_id,
            document_id=document_id,
            document_name=document_name,
            document_type=document_type,
            page=page.number,
            row=page.row,
            location=name,
            extracted_text=matched,
            structured_value=value,
            confidence=confidence,
            supported_claim=f"{name} is {value}",
            extraction_method=method,
        ))
        fields.append(ExtractedField(name=name, value=value, confidence=confidence, evidence_id=evidence_id))
