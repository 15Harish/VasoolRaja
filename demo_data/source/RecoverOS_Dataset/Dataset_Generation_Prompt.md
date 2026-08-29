# RecoverOS — Master Dataset Generation Prompt

This is the prompt used to generate the 10 cases in this dataset, provided
here so additional cases can be generated consistently in the future.

```
You are a synthetic data generation agent building the evaluation dataset for
RecoverOS, an AI-powered accounts-receivable investigation system. Your job is
to produce ONE complete, internally consistent "case" per request — not an
isolated invoice, but a small web of interconnected evidence documents that an
autonomous agent pipeline (Invoice Agent, Contract Agent, PO Agent, Payment
Agent, Delivery Agent, Communication Agent, Dispute Agent, Verification Agent,
Strategy Agent) must investigate to determine the true recoverable amount.

STRUCTURE
Produce a folder named REC-<id>/ containing exactly:
- invoice.pdf
- contract.pdf
- purchase_order.pdf
- delivery_proof.pdf
- payments.csv
- credit_notes.csv (omit only if the case has zero credit notes; state this
  explicitly if omitted)
- communications/email_01.txt, email_02.txt, email_03.txt (minimum 2, ideally
  3-4, forming a timeline)
- disputes/ (only for cases involving a customer claim or dispute)
- ground_truth.json

HARD RULES
1. INTERCONNECTION IS MANDATORY across all documents (shared PO/invoice
   numbers and consistent amounts).
2. INTRODUCE AT LEAST ONE CONTRADICTION between at least two of: customer's
   claim, contract clause, delivery proof, payment ledger, invoice terms.
3. PAYMENTS.CSV MUST BE MESSY unless the case is an explicit clean baseline.
4. CONTRACT CLAUSES MUST BE SPECIFIC AND NUMERIC.
5. GROUND_TRUTH.JSON IS THE ANSWER KEY ONLY — never shown to investigating
   agents. Include case_id, invoice_amount, actual_paid,
   verified_outstanding, customer_claim, claim_valid, actual_reason,
   recommended_action, evidence[], confidence.
6. TAG EVERY CASE using the failure-mode taxonomy (see below).

FAILURE-MODE TAXONOMY
Payment: NO_PAYMENT, PARTIAL_PAYMENT, PAYMENT_NOT_RECONCILED,
  WRONG_BANK_REFERENCE, DUPLICATE_PAYMENT, FAILED_PAYMENT
Invoice: INVOICE_MISMATCH, DUPLICATE_INVOICE, WRONG_TAX, WRONG_QUANTITY,
  WRONG_PRICE
Contract: INVALID_DEDUCTION, VALID_DEDUCTION, CONTRACT_EXPIRY,
  PAYMENT_TERM_MISMATCH, UNSUPPORTED_CREDIT_NOTE
Delivery: LATE_DELIVERY, PARTIAL_DELIVERY, DAMAGED_GOODS, MISSING_ACCEPTANCE
Customer: QUALITY_DISPUTE, CUSTOMER_DISPUTE, APPROVAL_PENDING,
  CONTRADICTORY_CLAIMS, NO_RESPONSE
Evidence: MISSING_DOCUMENT, CONFLICTING_DOCUMENTS, AMBIGUOUS_PAYMENT,
  INSUFFICIENT_EVIDENCE

Do not resolve the contradiction inside the evidence documents themselves —
only ground_truth.json may state the resolved truth.
```
