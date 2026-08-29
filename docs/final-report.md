# Vasool Raja final project report

Date: 28 August 2026

## Project status

**Local product and demonstration: PASS. Production deployment readiness: PARTIAL.** All six approved agents, the real FastAPI workflow, evidence-grounded Supervisor chat, human decision boundary, responsive frontend, fixed dataset benchmarks, and final protocol are implemented. Persistence and identity remain local/in-memory until Supabase and authentication are completed.

## Dataset inventory

Three supplied synthetic corpora are preserved under `demo_data/source/`: `data` (20 cases, 128 files), `RecoverOS_Structured_Case_Dataset` (10 cases, 72 files), and `RecoverOS_Dataset` (10 cases, 84 files). Total: **40 cases and 284 source files**: 45 CSV, 88 JSON, 80 PDF, and 67 text files. Answer keys are evaluator-only.

## Dataset split

The fixed project holdouts are `case_002`, `case_005`, `case_016`, `case_020`, `REC-1005`, `REC-1008`, `REC-2007`, and `REC-2009`. Agent benchmarks use eight REC-2000 development cases and the fixed REC-2007/REC-2009 holdouts. `data/case_015` remains quarantined from scalar scoring because its narrative conflicts with its ledger totals.

## Agent results

| Component | Result |
| --- | --- |
| Document Intelligence | 10/10 invoice-principal agreement; 414/414 valid citations; 0% unsupported claims |
| Payment Reconciliation | 10/10 confirmed-paid, 2/2 approved-credit, 14/14 curated decisions; 24/24 citations |
| Contract Intelligence | 26/26 clause retrieval and interpretation; 28/28 citations; missing-contract handling passed |
| Verification | 10/10 statuses, 9/9 numeric balances, 10/10 arithmetic and escalation; 466/466 citations |
| Recovery Strategist | 10/10 policy-compatible strategy; 5/5 unresolved review; 1/1 zero-balance safety; 466/466 links |
| Supervisor / Orchestrator | 10/10 routing, tools, lifecycle, strategy, events, and approval; 50/50 chat tool selections; 1,517/1,517 links |

Every benchmark reports a **0% unsupported evidence-link rate**.

## Cross-agent protocol results

All required handoffs passed: Document to Payment, Document to Contract, Payment plus Contract to Verification, Verification to the deterministic financial engine, Verification to Strategy, all specialists to Supervisor, Supervisor to chat, and Supervisor to human approval.

All required scenarios passed: normal (`REC-2001`), missing evidence (`REC-2009`), conflict (`REC-2010`), OCR (generated image-only invoice), payment ambiguity (`REC-2008`), contract ambiguity (conflicting cited clauses), unresolved Verification (`REC-2007` holdout), and prompt injection. Human-approval compliance was 100%; consequential actions executed: zero.

## Frontend and Supervisor communication

The React/Vite production build passes. The frontend uses actual investigation, event polling, evidence, conversation, and approval APIs. It includes case selection, multi-document upload, lifecycle metrics, real event timeline, recommendation review, evidence register, persistent chat, prompt suggestions, loading states, and responsive layout.

Supervisor chat persists history by case and selects only controlled tools for status, outstanding, evidence, missing information, conflicts, clauses, recommendations, verification reruns, safe drafts, and portfolio questions. Autonomous messages are derived from persisted workflow events, not timers or fabricated progress.

## Supabase status

**PARTIAL / not integrated into runtime.** Supabase CLI 2.116.0 is callable through `npx`, and an initial SQL migration exists. The CLI is not authenticated in the current terminal, the FastAPI stores are still in memory/local upload storage, and the migration lacks complete owner-bound RLS policies. No claim of live Supabase persistence is made.

## Security status

Implemented controls include upload validation, generated storage keys, case isolation, answer-key quarantine, citation validation, deterministic Decimal arithmetic, prompt-injection treatment as untrusted data, controlled Supervisor tools, explicit uncertainty, mandatory approval, and zero consequential-action capabilities. Remaining production controls include authenticated identity, complete RLS, malware scanning, managed encryption/storage policy, rate limiting, audit retention, and secret rotation. Any credential pasted into a conversation should be rotated and stored only in a secret manager or local untracked environment file.

## Docker status

**Configuration present; runtime unverified.** `backend/Dockerfile` and `docker-compose.yml` exist, but Docker is not installed on this Windows host, so images were not built or started.

## Test status

The complete backend suite passes: **123 tests**. All seven evaluation runners pass: Document, Payment, Contract, Verification, Strategy, Supervisor, and final protocol. The frontend production build and live Uvicorn health/OpenAPI smoke checks pass. A live seeded `case_001` investigation completed all seven LangGraph stages, preserved insufficient evidence, chose human review, returned 33 evidence IDs through grounded chat, and recorded approval without execution. The only test warning is Starlette's TestClient/httpx deprecation notice.

## Known limitations

- Cases, findings, events, conversations, recommendations, and approvals are in-memory and reset with the backend process.
- Original uploads use local ignored storage rather than Supabase Storage.
- Authentication and complete tenant RLS are not implemented.
- Docker cannot be validated until Docker Desktop/Engine is installed.
- PyMuPDF cannot load its native DLL on this host; tested `pypdf` and `pypdfium2`/Tesseract fallbacks are used.
- Recovery execution is intentionally outside scope; the product prepares and records decisions but never sends or enforces them.

## Local run commands

```powershell
cd "C:\Users\ASUS\Desktop\Vasool Raja\backend"
.\.venv\Scripts\python.exe -m uvicorn main:app --reload
```

In a second PowerShell terminal:

```powershell
cd "C:\Users\ASUS\Desktop\Vasool Raja\frontend"
npm.cmd run dev
```

Open `http://localhost:5173`; API documentation is at `http://localhost:8000/docs`.

## GitHub readiness

**NOT READY TO PUSH.** The checkout is on `master`, has no configured remote, no Git author name/email, no GitHub CLI, and contains the full uncommitted project work. Nothing was pushed. Before publishing, configure identity and authentication, add the intended GitHub remote, create a feature branch, review secrets and generated artifacts, rerun validation, commit, push, and open a pull request into `main` without force-pushing.
