"""Load raw invoice, payment, and credit documents without evaluation labels."""
from __future__ import annotations

import csv
import json
import re
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

from agents.document_intelligence import DocumentIntelligenceAgent
from schemas.payment_reconciliation import CreditRecord, PaymentRecord, PaymentReconciliationInput


class PaymentCaseSourceError(ValueError):
    pass


def parse_amount(value: str) -> Decimal:
    # Remove common currency labels before retaining decimal punctuation. A
    # value such as ``Rs.9,44,000.00`` otherwise leaves the abbreviation's dot
    # behind and becomes the invalid numeric string ``.944000.00``.
    without_currency = re.sub(r"(?i)\b(?:rs|inr)\.?\s*", "", str(value))
    cleaned = re.sub(r"[^0-9,.-]", "", without_currency)
    if cleaned.count(","):
        cleaned = cleaned.replace(",", "")
    try:
        return Decimal(cleaned)
    except InvalidOperation as exc:
        raise PaymentCaseSourceError(f"Invalid monetary amount: {value}") from exc


def parse_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        return None


def _first(row: dict[str, str], *names: str) -> str:
    for name in names:
        if row.get(name) is not None:
            return row[name].strip()
    return ""


def load_payment_records(case_id: str, path: Path) -> list[PaymentRecord]:
    raw_text = path.read_text(encoding="utf-8", errors="replace")
    physical_lines = raw_text.splitlines()
    rows = list(csv.DictReader(physical_lines))
    records: list[PaymentRecord] = []
    for index, row in enumerate(rows, start=2):
        if not any((value or "").strip() for value in row.values()):
            continue
        amount_text = _first(row, "amount", "payment_amount") or "0"
        records.append(PaymentRecord(
            payment_id=_first(row, "payment_id", "transaction_id") or f"{case_id}-payment-row-{index}",
            amount=parse_amount(amount_text),
            payment_date=parse_date(_first(row, "payment_date", "transaction_date", "date")),
            invoice_reference=_first(row, "invoice_id", "invoice_reference") or None,
            bank_reference=_first(row, "reference", "payment_reference", "utr") or None,
            status=_first(row, "status") or "UNKNOWN",
            source_document_id=f"{case_id}-{path.name}",
            source_document_name=path.name,
            source_row=index,
            raw_text=(
                physical_lines[index - 1]
                if index - 1 < len(physical_lines)
                else ",".join(str(value or "") for value in row.values())
            ),
        ))
    return records


def load_credit_records(case_id: str, paths: list[Path]) -> list[CreditRecord]:
    records: list[CreditRecord] = []
    for path in paths:
        if path.suffix.lower() == ".csv":
            raw_text = path.read_text(encoding="utf-8", errors="replace")
            physical_lines = raw_text.splitlines()
            for index, row in enumerate(csv.DictReader(physical_lines), start=2):
                if not any((value or "").strip() for value in row.values()):
                    continue
                records.append(CreditRecord(
                    credit_id=_first(row, "credit_note_id", "credit_id") or f"{case_id}-credit-row-{index}",
                    amount=parse_amount(_first(row, "amount", "credit_amount") or "0"),
                    credit_date=parse_date(_first(row, "date", "credit_date")),
                    invoice_reference=_first(row, "invoice_reference", "invoice_id") or None,
                    status=_first(row, "status") or "UNVERIFIED",
                    reason=_first(row, "reason") or None,
                    source_document_id=f"{case_id}-{path.name}",
                    source_document_name=path.name,
                    source_row=index,
                    raw_text=(
                        physical_lines[index - 1]
                        if index - 1 < len(physical_lines)
                        else ",".join(str(value or "") for value in row.values())
                    ),
                ))
        elif path.suffix.lower() == ".json":
            raw_text = path.read_text(encoding="utf-8", errors="replace")
            data = json.loads(raw_text)
            records.append(CreditRecord(
                credit_id=str(data.get("credit_note_id") or data.get("credit_id") or f"{case_id}-{path.stem}"),
                amount=parse_amount(str(data.get("amount") or data.get("credit_amount") or data.get("credit_amount_requested") or "0")),
                credit_date=parse_date(data.get("date") or data.get("credit_date")),
                invoice_reference=data.get("invoice_reference") or data.get("invoice_id"),
                status=str(data.get("status") or "UNVERIFIED"),
                reason=data.get("reason"),
                source_document_id=f"{case_id}-{path.name}",
                source_document_name=path.name,
                raw_text=raw_text,
            ))
    return records


def load_payment_case(case_id: str, case_dir: Path) -> PaymentReconciliationInput:
    invoice_candidates = [
        case_dir / "invoice.json",
        case_dir / "invoice.pdf.txt",
        case_dir / "invoice.pdf",
    ]
    invoice_path = next((path for path in invoice_candidates if path.is_file()), None)
    payments_path = case_dir / "payments.csv"
    if invoice_path is None or not payments_path.is_file():
        raise PaymentCaseSourceError(f"Case {case_id} is missing invoice or payment input.")

    invoice_finding = DocumentIntelligenceAgent().analyze(case_id, invoice_path, f"{case_id}-invoice")
    invoice_number_field = next((field for field in invoice_finding.fields if field.name == "invoice_number"), None)
    amount_field = next((field for field in invoice_finding.fields if field.name == "total_amount"), None)
    if not invoice_number_field or not amount_field:
        raise PaymentCaseSourceError(f"Case {case_id} invoice lacks a verifiable number or total amount.")
    invoice_evidence = next(
        evidence for evidence in invoice_finding.evidence if evidence.evidence_id == amount_field.evidence_id
    )
    credit_paths = sorted(
        path for path in case_dir.rglob("*")
        if path.is_file() and path.name.lower() in {"credit_note.json", "credit_notes.csv"}
    )
    return PaymentReconciliationInput(
        case_id=case_id,
        invoice_number=invoice_number_field.value,
        invoice_amount=parse_amount(amount_field.value),
        invoice_evidence=invoice_evidence,
        payments=load_payment_records(case_id, payments_path),
        credits=load_credit_records(case_id, credit_paths),
    )


def load_payment_case_from_documents(
    case_id: str,
    documents: dict[str, Path],
) -> PaymentReconciliationInput:
    """Build reconciliation input from case-owned originals keyed by display name."""
    invoice_candidates = sorted(
        ((name, path) for name, path in documents.items() if name.casefold().startswith("invoice")),
        key=lambda item: (
            0 if item[0].casefold().endswith(".json") else
            1 if item[0].casefold().endswith(".pdf.txt") else 2
        ),
    )
    if not invoice_candidates:
        raise PaymentCaseSourceError(f"Case {case_id} is missing an invoice input.")
    invoice_name, invoice_path = invoice_candidates[0]
    invoice_finding = DocumentIntelligenceAgent().analyze(case_id, invoice_path, f"{case_id}-invoice")
    invoice_number_field = next((field for field in invoice_finding.fields if field.name == "invoice_number"), None)
    amount_field = next((field for field in invoice_finding.fields if field.name == "total_amount"), None)
    if not invoice_number_field or not amount_field:
        raise PaymentCaseSourceError(f"Case {case_id} invoice lacks a verifiable number or total amount.")
    invoice_evidence = next(
        evidence for evidence in invoice_finding.evidence if evidence.evidence_id == amount_field.evidence_id
    )
    payments = next(
        (path for name, path in documents.items() if name.casefold() == "payments.csv"),
        None,
    )
    credits = [
        path for name, path in documents.items()
        if name.casefold() in {"credit_note.json", "credit_notes.csv"}
    ]
    return PaymentReconciliationInput(
        case_id=case_id,
        invoice_number=invoice_number_field.value,
        invoice_amount=parse_amount(amount_field.value),
        invoice_evidence=invoice_evidence,
        payments=load_payment_records(case_id, payments) if payments else [],
        credits=load_credit_records(case_id, sorted(credits)),
    )
