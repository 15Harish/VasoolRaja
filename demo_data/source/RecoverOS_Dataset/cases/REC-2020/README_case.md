# REC-2020 — OCR / Scanned-Document Stress Test

This case is structurally different from REC-2001..2016: its purpose is to
validate the **document ingestion pipeline itself** (PDF parser -> OCR
fallback -> confidence scoring), not to test agent reasoning. All other
cases in this dataset use `.pdf.txt` plain-text placeholders and therefore
never exercise OCR at all.

## Files

- `invoice_scanned_clean.pdf` — a real, image-only PDF (no text layer) of a
  clean invoice scan. Confirms the OCR fallback path activates and correctly
  reads a clean scan.
- `invoice_scanned_rotated_90.pdf` — the same invoice content, physically
  rotated 90 degrees before rendering to PDF. Naive OCR without rotation
  correction will misread this; use it to verify any rotation-detection/
  correction logic in the parser.
- `invoice_scanned_poor_quality.pdf` — the same invoice with added visual
  noise and resolution loss, simulating a low-quality scan. Expect OCR to
  recover most fields but with lower confidence and possibly minor character
  errors (e.g. punctuation) — use it to verify confidence scoring degrades
  appropriately rather than reporting false certainty.
- `contract.pdf.txt`, `purchase_order.pdf.txt`, `payments.csv`,
  `communications/email_01.txt` — supporting plain-text documents, consistent
  with the invoice content, so the case can also be run through the full
  agent pipeline once extraction is verified.

## Verified content of the underlying invoice (ground truth for OCR accuracy)

  Invoice No: INV-202099
  Invoice Date: 04 August 2026
  Due Date: 03 October 2026
  PO Reference: PO-202099
  Seller: Bharat Precision Tools Pvt Ltd
  Buyer: Coastal Retail Fixtures Ltd
  500 units x Rs.1,600.00 = Rs.8,00,000.00
  GST @18% = Rs.1,44,000.00
  Total = Rs.9,44,000.00
  Payment Terms: Net 45 from invoice date

## Suggested evaluation

Run each of the three scanned PDFs through `document_processing.parser`
independently and check:
1. `pdf_text` extraction correctly returns empty/near-empty (confirms no
   text layer exists, i.e. this genuinely forces the OCR path).
2. OCR extraction recovers the invoice number, amount, and dates above.
3. The rotated variant either (a) is corrected and read properly if your
   parser has rotation-detection, or (b) is at minimum flagged as low
   confidence / extraction-uncertain rather than silently returning garbled
   text as if it were reliable.
4. The poor-quality variant returns a visibly lower confidence score than
   the clean scan, even if the text is mostly recovered correctly.
