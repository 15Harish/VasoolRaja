# Dataset sources

The primary synthetic corpus is copied from the user-supplied `15Harish/VasoolRaja` repository at the pinned paths below.

- `data/`: 20 cases (`case_001`–`case_020`) with master case labels, structured invoice and contract JSON, PDFs, payment CSVs, evidence, and ground truth. The backend demo seed reads `data/master_cases.csv` directly.
- `RecoverOS_Structured_Case_Dataset/`: 10 document-rich cases (`REC-1001`–`REC-1010`) with invoices, contracts, purchase orders, delivery proofs, communications, payment records, and ground truth.
- `RecoverOS_Dataset/`: 10 additional document-text cases (`REC-2001`–`REC-2010`) imported from the user-provided `RecoverOS_Dataset.zip`; includes structured case and ground-truth schemas.

Source URLs:

- https://github.com/15Harish/VasoolRaja/tree/main/data
- https://github.com/15Harish/VasoolRaja/tree/main/RecoverOS_Structured_Case_Dataset

These files are synthetic demonstration data, not production customer records.
