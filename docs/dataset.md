# Dataset inventory and evaluation plan

All supplied corpora are preserved under `demo_data/source/` and treated as synthetic engineering data.

| Corpus | Cases | Files | CSV | JSON | PDF | TXT |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `data` | 20 (`case_001`–`case_020`) | 128 | 21 | 66 | 40 | 0 |
| `RecoverOS_Structured_Case_Dataset` | 10 (`REC-1001`–`REC-1010`) | 72 | 11 | 10 | 40 | 10 |
| `RecoverOS_Dataset` | 10 (`REC-2001`–`REC-2010`) | 84 | 13 | 12 | 0 | 57 |
| **Total** | **40** | **284 source files** | **45** | **88** | **80** | **67** |

`RecoverOS_Dataset` represents document artifacts as `*.pdf.txt`, not binary PDFs. Dataset validation found all 88 JSON files parseable, all 45 CSV files parseable, all 80 PDFs accepted by `pdfinfo`, and all text-like files decodable as UTF-8. There are no zero-byte files.

Every corpus contains `ground_truth.json` answer keys. Those files are evaluator-only. Production seed code reads no `master_cases.csv` labels and excludes every `ground_truth.json` from case document manifests.

## Project split v1

The broader project split is fixed rather than hash-derived: `case_002`, `case_005`, `case_016`, `case_020`, `REC-1005`, `REC-1008`, `REC-2007`, and `REC-2009` are holdout cases. `data/case_015` is quarantined from scalar scoring because its ground-truth narrative double-counts a payment despite the ledger and total-paid fields agreeing on ₹200,000.

For the Document Intelligence benchmark, `REC-2001`–`REC-2006`, `REC-2008`, and `REC-2010` are development cases. `REC-2007` and `REC-2009` are held out until final evaluation.
