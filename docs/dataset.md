# Dataset inventory and evaluation plan

The supplied synthetic corpus lives under `demo_data/source/RecoverOS_Dataset/` and is organized around receivables cases. Production demo loading excludes every `ground_truth.json`; evaluator modules are the only runtime paths permitted to read answer keys.

| Corpus | Case folders | Active cases | Files | CSV | JSON | Binary PDF | Text-backed documents |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `RecoverOS_Dataset` | 17 | 16 | 142 | 20 | 19 | 3 | 97 |

`REC-2001` through `REC-2016` form the active demo corpus. `REC-2020` is an archived OCR stress fixture containing clean, degraded, and rotated image-only PDFs; it is excluded centrally from demo and dynamic evaluation discovery.

Most active-case document fixtures use the `*.pdf.txt` suffix. They preserve document roles and page-oriented evidence for deterministic local evaluation, but they are not binary PDFs and do not prove production OCR quality. The three binary PDFs belong to `REC-2020` and require Tesseract for OCR evaluation.

The active cases cover payment, invoice/PO, contract, delivery, credit-note, dispute, communication, missing-evidence, and conflicting-evidence scenarios. Difficulty labels and expected outcomes are stored only in evaluator-owned ground truth. Benchmark outputs under `artifacts/evaluations/` are synthetic internal results and must not be presented as production accuracy.

## Isolation rule

- Demo manifests exclude files named `ground_truth.json`.
- Production agents receive case documents and structured findings only.
- Evaluation modules may load ground truth after an agent run to score the result.
- Adding a new loader requires a test proving that answer-key paths cannot enter an agent manifest.
