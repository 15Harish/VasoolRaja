# RecoverOS Evaluation Dataset — v1 (10 Core Cases)

This dataset was generated using the RecoverOS master generation prompt
(see `Dataset_Generation_Prompt.md`) and provides 10 interconnected
receivable cases for benchmarking an autonomous AR-investigation agent
pipeline (Invoice Agent, Contract Agent, PO Agent, Payment Agent,
Delivery Agent, Communication Agent, Dispute Agent, Verification Agent,
Strategy Agent).

## Structure

```
RecoverOS_Dataset/
├── cases/
│   ├── REC-2001/ ... REC-2010/
│   │   ├── invoice.pdf.txt
│   │   ├── contract.pdf.txt          (absent by design in REC-2009)
│   │   ├── purchase_order.pdf.txt
│   │   ├── delivery_proof.pdf.txt
│   │   ├── payments.csv
│   │   ├── credit_notes.csv          (only where relevant)
│   │   ├── communications/email_*.txt
│   │   ├── disputes/*                (only where relevant)
│   │   └── ground_truth.json         (answer key — never feed to agents)
├── case_index.csv
├── schemas/
│   ├── case_schema.json
│   └── ground_truth_schema.json
└── README.md
```

> Note: document files are provided as `.pdf.txt` (plain text with PDF-style
> formatting) rather than binary PDFs, so they're directly readable/editable
> and easy to feed into an LLM pipeline. Convert to real `.pdf` with any
> text-to-PDF renderer if your pipeline requires actual PDF binaries.

## Usage

1. Feed each case's document set (everything **except** `ground_truth.json`)
   to your agent pipeline.
2. Let the pipeline produce a final decision: recoverable amount, claim
   validity, reasoning, recommended action, confidence.
3. Score against `ground_truth.json` for that case.
4. Use `case_index.csv` for a one-line-per-case summary when building a
   scoring dashboard.

## Case Summary

| Case | Primary Category | Extreme Condition |
|---|---|---|
| REC-2001 | NO_PAYMENT | Control case — zero ambiguity |
| REC-2002 | INVOICE_MISMATCH | 25%+ PO vs invoice price gap |
| REC-2003 | INVALID_DEDUCTION | Deduction below contract's delay threshold |
| REC-2004 | VALID_DEDUCTION | Deduction above threshold, correctly calculated |
| REC-2005 | PARTIAL_PAYMENT / RECONCILIATION | Multiple unreferenced/failed transactions |
| REC-2006 | DAMAGED_GOODS | Pending vs approved credit notes conflated |
| REC-2007 | CONTRADICTORY_CLAIMS | Overstated delay + below-threshold + unverifiable verbal claim |
| REC-2008 | DUPLICATE_PAYMENT | Same-amount, unreferenced second payment |
| REC-2009 | MISSING_DOCUMENT | Contract entirely absent — abstain/escalate test |
| REC-2010 | CONTRACT_EXPIRY | Expired contract + PO-timing grandfathering wrinkle |

## Design Principles

- **Interconnection is mandatory.** Every document in a case references the
  same PO/invoice numbers and consistent amounts.
- **At least one contradiction per case**, sized and placed deliberately.
- **Payments ledgers are messy** except in the control case.
- **Ground truth is the only place resolution is stated.** Evidence
  documents never resolve their own contradictions.
- **Low/Medium confidence is a legitimate output**, not a failure — cases
  REC-2005, REC-2008, REC-2009, and REC-2010 are designed so an honest
  "I don't have enough evidence" or partial-confidence answer is the
  *correct* answer, not a cop-out.
