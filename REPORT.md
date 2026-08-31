# Vasool Raja - Complete Technical & Product Audit

## Core-Idea Alignment Refresh (2026-08-31)

The repository remains aligned with the RecoverOS master idea: it investigates receivables as evidence-connected cases, reconciles amounts deterministically, exposes uncertainty and conflicts, verifies conclusions independently, recommends conservative next actions, and requires human approval. It has not become a generic accounting dashboard, invoice chatbot, or autonomous collection bot.

This refresh found and corrected three concrete presentation/requirements drifts:

1. Routing now follows the intended guided entry: `/` opens the product landing page, `/about` remains an alias, and the live investigation dashboard loads only after the user selects a dashboard button linking to `/dashboard`.
2. Landing copy claimed seven specialist agents. The runtime has six specialists plus the Supervisor, so the copy now states six specialists and keeps orchestration distinct.
3. `docs/dataset.md` described obsolete 40-case corpora. It now documents the actual 17 folders, 16 active cases, 142 files, and the evaluator-only ground-truth boundary. Setup documentation now also states that moved virtual environments must be recreated and that scanned production uploads require Tesseract.

Verified after these changes with a clean workspace-local Python environment:

- Backend: **142 passed, 0 failed** (two dependency deprecation warnings).
- Live API analysis: HTTP 200; **16/16 cases completed**, zero failures, `analysis_complete=true`.
- Frontend: TypeScript and Vite production build passed.

Remaining deviations are deliberate scope gaps, not hidden implementation claims: no authentication/tenant isolation, no durable database, no separate Delivery or Communication Agent, no highlighted PDF evidence deep links, and no external action execution. The largest master-prompt P0 gap is production proof of OCR reliability: OCR code and fallback states exist, but the active corpus is text-backed and the binary OCR fixture is archived. These constraints must remain explicit in demos and documentation.

Audit date: 2026-08-31. Current validation refresh: 2026-08-31. This report describes the code and runtime behavior that exists in the repository. It does not treat names, README claims, or UI copy as proof of execution.

## 1. Executive Summary

Vasool Raja is a local FastAPI + React/Vite application for evidence-backed receivables investigation. The production-facing entry point is `backend/main.py`. On dashboard load, the frontend calls `POST /api/v1/demo/analyze`; this discovers case folders, builds safe document manifests, and runs `agents.supervisor.SupervisorAgent.run` for each case. The current runtime discovers 16 active RecoverOS cases. `REC-2020` remains in the repository as an archived OCR stress fixture but is excluded centrally from active demo and dynamic evaluation discovery.

The core workflow is real and auditable: document extraction creates citations, payment reconciliation uses `Decimal` arithmetic, contract rules are cited, Evidence links claims to sources, Verification independently recalculates the balance, and Recovery Strategy chooses a conservative action. The Supervisor is now a repeated observe-plan-route LangGraph controller rather than a simple sequential pipeline. Its deterministic safety policy selects from typed actions, while an optional Gemini planner may choose only among prevalidated safe proposals; unsupported model proposals are blocked.

Gemini integration is real but optional. When `GEMINI_API_KEY` and `GEMINI_MODEL` are set, the document extractor calls Gemini for structured fields, the other specialists call it for bounded narrative summaries, and the Supervisor may request a typed `SupervisorPlanProposal`. Every amount, verification result, approval state, and allowed routing boundary is still produced or constrained by local deterministic code. Supervisor chat can also call Gemini for an open-ended answer; otherwise keyword-grounded answers are used.

Current validation result: the React/TypeScript production build passes and the backend suite reports **142 passed, 0 failed** (one dependency deprecation warning). A live `/demo/analyze` run completed all 16 active cases with zero failures. The API, frontend, nested-folder document finding/content preview, and approval flow return HTTP 200. Approval remained non-executing.

There is no implemented Delivery Intelligence Agent, Communication Agent, or autonomous action executor. Email and WhatsApp are lightweight browser links around an unsent draft. Approval changes lifecycle and records an event, but it never executes an external action.

## 2. Current Architecture

### Repository map

- `backend/main.py`: FastAPI application, API routes, global agent instances, in-memory stores.
- `backend/agents/`: Document, Payment, Contract, Evidence, Verification, Recovery Strategy, and Supervisor implementations. `agents/agents.py` is an older simplified implementation.
- `backend/workflows/supervisor.py`: a second, legacy LangGraph pipeline using the older domain model.
- `backend/schemas/`: Pydantic contracts for specialist findings, evidence, verification, strategy, and Supervisor responses.
- `backend/core/`: settings, Gemini adapters, and circuit breaker.
- `backend/*_processing/`: document parsing, payment/credit loading, contract path lookup, and raw verification snapshots.
- `backend/services/`: demo manifest creation, local upload storage, in-memory stores, analytics, Supervisor tools, and normalized result adapters.
- `frontend/src/main.tsx`: routed dashboard shell, dashboard, cases, agent views, case workspace, payment/contract/evidence/verification/recommendation panels, and Supervisor chat.
- `frontend/src/LandingPage.tsx` and `AgentFlowPreview.tsx`: marketing/illustrative landing UI; the preview data is static.
- `demo_data/source/RecoverOS_Dataset/`: 17 case folders, raw documents, payments, and evaluator-only `ground_truth.json` files.
- `tests/`: unit, integration, adversarial, and agent tests. `backend/evaluation/` contains evaluator programs that read ground truth; these are not production paths.

### Runtime architecture

```text
React App
  -> POST /api/v1/demo/analyze
  -> make_demo_cases() (raw files only; ground_truth excluded)
  -> SupervisorAgent.graph (LangGraph)
       -> observe case state -> choose a constrained next action
       -> run/retry/skip a specialist, request information, verify, or stop
       -> loop back to planning after each executable step
       -> Recovery Strategy only after final Verification
       -> final event / approval required / resolved / human review
  -> in-memory stores and JSON API
  -> dashboard and case workspace
```

Uploaded originals are kept below `backend/var/uploads/` behind generated storage keys. Cases, findings, conversations, events, and recommendations live in process memory (`backend/services/store.py`) and disappear on restart.

## 3. Actual End-to-End Workflow

1. `frontend/src/main.tsx` mounts `App` and posts to `/demo/analyze` before showing the dashboard.
2. `services.demo.make_demo_cases()` scans `RecoverOS_Dataset/cases`, resolves a buyer name from source text, and excludes every `ground_truth.json` from the manifest.
3. `SupervisorAgent.run()` appends an investigation event and invokes a compiled `StateGraph` with a recursion limit of 36.
4. `_plan()` observes stored case state, obtains the deterministic safe decision from `_deterministic_plan()`, optionally asks Gemini for a typed proposal from `_allowed_plans()`, validates that proposal, and records `PLAN_CREATED`. `_route()` then dispatches the validated action. Each executable agent node loops back to `plan`.
5. `SupervisorTools` resolves only case-owned allowlisted paths, invokes the specialist, stores its finding, and writes a compact finding into `CaseState.agent_findings`.
6. Verification creates a `VerifiedFinancialState` only when citations, payment arithmetic, invoice/PO checks, and relevant contract/delivery checks can be evaluated.
7. Strategy refuses to recommend a consequential step for unresolved or non-final verification; it returns `human_review` instead.
8. `_decision_summary()` derives the public `MoneyStuck` explanation from stored findings and the current validated Supervisor decision. Its financial and evidence claims remain deterministic even when Gemini supplied an allowed planning proposal.
9. The frontend fetches the Supervisor result plus specialist findings and renders them in separate case tabs.
10. Approval calls `/supervisor/approval`. `apply_approval()` records the decision and lifecycle but explicitly performs no external action.

The live dataset run observed after stabilization returned 16 active cases, 16 completed, zero failed, and `analysis_complete=true`. `REC-2020` did not appear in cases, analytics, agent statistics, or the analysis response.

## 4. Agent-by-Agent Audit

### Document Intelligence

**Status: IMPLEMENTED; WORKING BUT LIMITED.**

- Location: `backend/agents/document_intelligence.py`, class `DocumentIntelligenceAgent`.
- Inputs: a case ID, a raw path, and an optional document ID.
- Outputs: `schemas.document_intelligence.DocumentFinding` with classification, fields, missing fields, extraction status, citations, warnings, and security flags.
- Deterministic behavior: filename/content classification and regex extraction in `_classify()` and `_extract_page()`; every extracted field receives a generated evidence ID and source/page citation.
- Gemini behavior: `GeminiDocumentExtractor.extract()` receives filename and up to 100,000 characters of page text and may return typed fields. `_validated_gemini_output()` discards unsupported fields, missing pages, or fields whose quote/value cannot be found verbatim in the parsed page.
- Security: instruction-like text is flagged as untrusted; it is not executed.
- Error handling: explicit `failed` or `ocr_unavailable` state; no fabricated OCR text.
- Limitation: image-only PDFs still require OCR tooling. The archived `REC-2020` stress fixture demonstrates that limitation, but no active demo case depends on it and no OCR installation is required for the active corpus.

### Contract Intelligence

**Status: IMPLEMENTED; DETERMINISTIC / NOT ACTUALLY AI-DRIVEN FOR DECISIONS.**

- Location: `backend/agents/contract_intelligence.py`, class `ContractIntelligenceAgent`.
- Inputs: case ID and contract paths; supports text/PDF/JSON.
- Outputs: `ContractFinding` with one `ContractRule` for every `ContractRuleCategory`, statuses `supported`, `ambiguous`, or `not_found`, and clause citations.
- Deterministic behavior: section segmentation, keyword category detection, structured-value regexes, ambiguity markers, and JSON field mapping.
- Gemini behavior: a `GeminiStructuredReasoner` receives the complete finding and may replace only `semantic_summary`; it cannot change rule status, clauses, or evidence.
- Limitation: no legal interpretation beyond the coded categories and patterns. A missing contract is represented as missing evidence.

### Payment Reconciliation

**Status: IMPLEMENTED and EXECUTED.**

- Location: `backend/agents/payment_reconciliation.py`, class `PaymentReconciliationAgent`; loading in `backend/payment_processing/loader.py`.
- Inputs: typed invoice, payment, credit-note records, invoice evidence, and known references.
- Outputs: `PaymentFinding` with per-transaction dispositions, match confidence, reasons, evidence IDs, and a financial summary.
- Deterministic behavior: exact invoice/reference matching, status sets for completed/failed/pending, duplicate payment IDs and bank references, near-reference ambiguity, approved-credit filtering, and `Decimal` arithmetic.
- Formula: `invoice_amount - verified_payments - approved_credits`; Verification later applies contractual deductions.
- Gemini behavior: bounded narrative summary only; it is instructed not to alter decisions or arithmetic.
- Frontend: the case Payments tab displays transaction ID, date, amount, invoice reference, UTR/bank reference, source status, matched amount, confidence, reason, and source citation. This is a real backend handoff, not a generic “action required” placeholder.

### Delivery Intelligence

**Status: NOT IMPLEMENTED as a separate agent.**

Delivery proof is classified by Document Intelligence and interpreted in `EvidenceAgent._cross_document_claims()` and `VerificationAgent._verify_delivery_deduction()`. There is no `DeliveryIntelligenceAgent` class, delivery-specific schema, or delivery API route. The architecture therefore has delivery reasoning, but not an independently delegated delivery specialist.

### Evidence Agent

**Status: IMPLEMENTED; deterministic cross-reference with optional LLM wording.**

- Location: `backend/agents/evidence.py`, class `EvidenceAgent`.
- Inputs: document findings, PaymentFinding, and optional ContractFinding.
- Outputs: `EvidenceFinding` containing claim status, supporting/contradicting links, missing evidence, scores, statistics, and confidence.
- Deterministic behavior: document claims, payment/credit claim statuses, contract claim linking, invoice/PO price comparison, and late-delivery deduction cross-checks.
- Gemini behavior: `GeminiEvidenceReasoning` may supply an explanation for an existing claim ID. The code intersects returned IDs with known claims and caps the resulting confidence; it cannot invent evidence or alter status/scores.
- Limitation: claim matching is rule/keyword based and is not a general semantic graph.

### Verification Agent

**Status: IMPLEMENTED; WORKING BUT LIMITED.**

- Location: `backend/agents/verification.py`, class `VerificationAgent`.
- Inputs: all specialist findings plus raw source snapshots.
- Outputs: `VerificationFinding`, `EvidenceAudit`, checks, resolved/unresolved conflicts, missing evidence, and optional `VerifiedFinancialState`.
- Deterministic behavior: citation text presence, evidence-link integrity, payment disposition arithmetic, invoice/PO identifiers and pricing, contract validity timing, delivery penalty formula, verbal-approval escalation, and approved credit-note conditions.
- Financial arithmetic is authoritative Python `Decimal` logic in `financial_engine/calculations.py`.
- Gemini behavior: summary only, with explicit instruction not to change status, links, or calculations.
- Limitation: finality is conservative and depends on recognized wording and source names. Unsupported or unrecognized document formats cause review rather than inference.

### Recovery Strategy Agent

**Status: IMPLEMENTED; DETERMINISTIC POLICY ENGINE.**

- Location: `backend/agents/recovery_strategy.py`, class `RecoveryStrategistAgent`.
- Inputs: VerificationFinding and recovery context (days overdue, risk, dispute status, previous attempts, communication summary).
- Outputs: `RecoveryRecommendation` and, for suitable actions, an unsent `RecoveryDraft`.
- Deterministic behavior: ordered rules for human review, zero balance, invoice correction, delivery negotiation, credit/dispute negotiation, relationship risk, age/attempt escalation, partial payment follow-up, reminder, and generic follow-up.
- Gemini behavior: rewrites only the preselected rationale (`GeminiNarrative`). Action, amount, confidence, approval requirement, and execution status remain local.
- Safety: `requires_human_approval=True`, `consequential_action_executed=False`, and draft `execution_status="not_executed"` are defaults and are preserved.

### Supervisor Agent

**Status: IMPLEMENTED CONSTRAINED AGENTIC SUPERVISOR; WORKING BUT NOT FULLY GENERAL.**

- Location: `backend/agents/supervisor.py`, class `SupervisorAgent`; controlled tools in `backend/services/supervisor_tools.py`.
- Inputs: case ID and `SupervisorRunRequest` context.
- Outputs: `SupervisorRunResult` with route, tools, events, specialist results, decision, money-stuck explanation, missing/blocking issues, and review flag.
- It has a real compiled LangGraph with looping edges from each executable node back to `plan` and conditional routing from `_route()`.
- `_observe()` assembles completed/failed/skipped agents, readable/missing/OCR-blocked documents, payment ambiguity, contract ambiguity, evidence conflicts, verification finality, strategy state, approval state, retry counts, previous attempts, and recent events.
- `_deterministic_plan()` can produce `RUN_AGENT`, `RETRY_AGENT`, `SKIP_AGENT`, `REQUEST_MISSING_DOCUMENT`, `REQUEST_PAYMENT_CONFIRMATION`, `RECONCILE_CONFLICT`, `VERIFY`, `HUMAN_REVIEW`, `PROCEED_TO_STRATEGY`, `REQUEST_APPROVAL`, and `RESOLVE_CASE`. Agent exceptions are captured and retried up to `MAX_AGENT_RETRIES = 2`; terminal information/review/approval/resolve decisions are handled in `_finalize()`.
- Gemini may return a typed `SupervisorPlanProposal`, but only from `_allowed_plans()`. `_proposal_allowed()` prevents it from selecting an unsafe target/action; financial values, evidence, verification finality, approval, and external execution remain outside model authority.
- It still does not dynamically invent arbitrary tools or goals, execute an approved external action, ingest newly requested evidence within the same run, or use an LLM to override the safe deterministic route. On ordinary complete cases, dependencies still naturally yield Document -> Payment -> Contract -> Evidence -> Verification -> Strategy.
- `chat()` first uses `_keyword_answer()` for grounded retrieval. If Gemini is configured it may use `_ai_answer()` for open-ended prose, but the AI chat response does not mutate case state.

## 5. Gemini / LLM Audit

### Configuration and client path

`backend/core/settings.py` reads `GEMINI_API_KEY` and `GEMINI_MODEL`; both must be present for `gemini_configured=True`. The default example model is `gemini-flash-latest`. `GeminiCircuitBreaker` suppresses repeated failures for 15 seconds, or 60 seconds for a 429.

### Actual calls

| Caller | API call | Payload | Parsed response | Effect on decisions |
|---|---|---|---|---|
| `GeminiDocumentExtractor.extract` | `client.models.generate_content` with `GeminiDocumentExtraction` schema | filename plus page text, wrapped as untrusted document data | typed document type and fields with page/quote/confidence | Can add validated fields and evidence; local extraction and classification remain authoritative for conflicts and unsupported values |
| `PaymentReconciliationAgent.reconcile` | `GeminiStructuredReasoner.reason` with `GeminiNarrative` | complete deterministic `PaymentFinding` | summary/confidence | Summary text only; payment decisions and arithmetic are local |
| `ContractIntelligenceAgent.analyze_paths` | same reasoner | complete deterministic `ContractFinding` | summary/confidence | Summary text only; rule status and clauses are local |
| `EvidenceAgent.analyze` | reasoner with `GeminiEvidenceReasoning` | claim IDs, claim text, statuses, scores, evidence IDs | explanations keyed by existing claim IDs | Replaces explanation and caps confidence; cannot create/change claims or links |
| `VerificationAgent.verify` | reasoner with `GeminiNarrative` | complete deterministic `VerificationFinding` | summary/confidence | Summary only |
| `RecoveryStrategistAgent._recommendation` | reasoner with `GeminiNarrative` | preselected recommendation | rewritten rationale | Cannot change action, figures, evidence, or approval state |
| `SupervisorAgent._plan` | `GeminiStructuredReasoner.reason` with `SupervisorPlanProposal` | structured observation plus deterministic `allowed_actions` | one typed next-action proposal | May select among already-safe alternatives; invalid proposals are blocked and deterministic planning is retained |
| `SupervisorAgent._ai_answer` | direct Gemini client, `gemini_model` | case summary, financial prose, recommendation prose, recent timeline, limited evidence count, conversation history, current question | free text | Affects only chat wording and inferred UI metadata; does not alter stored findings or recommendations |

### Direct answers

- **Is Gemini actually called?** Yes, when configured and the SDK/network are available.
- **Does Gemini meaningfully contribute intelligence?** **PARTIALLY.** It can contribute validated document fields, user-facing narrative, open-ended chat, and a bounded choice among deterministic safe Supervisor plans. It cannot create an allowed action, alter arithmetic or verification finality, authorize execution, or override approval controls.
- **Does the app still work without Gemini?** Yes for the deterministic extraction, reconciliation, contract, evidence, verification, strategy, Supervisor routing, and keyword chat paths. Narrative fields are absent or carry a safe warning.
- **Are prompts actually executed?** The prompts are inline strings in the client/agent methods above and are passed to `generate_content`; there is no separate prompt registry.

## 6. Deterministic vs AI Logic

Legitimate deterministic logic includes Decimal balance calculations, payment-status classification, exact reference matching, duplicate quarantine, contract category detection, citation checks, conflict detection, verification gates, and recovery safety thresholds. These are appropriate places not to delegate arithmetic or authorization to a model.

The following can look AI-driven in the product but are not model decisions:

- Recovery action selection is an ordered `if` policy in `RecoveryStrategistAgent.recommend()`.
- Supervisor routing boundaries are an ordered `_deterministic_plan()` safety policy; Gemini can choose only among the proposals that policy explicitly allows.
- `_keyword_answer()` is fixed phrase matching for most chat questions.
- The landing-page product preview contains static values such as “10 active cases”, `Rs.6,00,000`, and a fictitious preview case `REC-2004` card; it is not API data.
- `AgentFlowPreview.tsx` animates a fixed seven-stage demo sequence and a static `Rs.6,00,000` result.
- The older `backend/agents/agents.py` contains a simplified hardcoded pipeline and recommendation policy. It is not imported by `backend/main.py`, but `backend/workflows/supervisor.py` still imports it, creating a second behavior path.

## 7. Supervisor Agentic Capability

**Direct verdict: PARTIALLY.**

The implementation has independent specialist responsibilities, shared case-scoped stores, structured handoffs, a repeated observe/plan loop, conflict reconciliation, bounded retries, skip behavior, information requests, a verification gate, resolution, and human-review escalation. It can avoid rerunning existing findings or rerun failed stages within a fixed retry limit. The route and plan history are observable in `SupervisorRunResult`, and each planning/execution step produces typed events.

It is not a fully open-ended planner. The deterministic policy defines the legal actions and dependency order, the model receives only safe alternatives, and terminal requests do not autonomously obtain documents or payment confirmation. There is deliberately no `EXECUTE_APPROVED_ACTION` path. Therefore Vasool Raja is genuinely agentic within a constrained investigation graph, but not an autonomous general-purpose recovery agent.

## 8. Agent-to-Agent Handoff

Handoffs are mostly strong and case-isolated:

- Document findings are collected by case ID and passed to Evidence and Verification.
- Payment loader builds typed `PaymentRecord`/`CreditRecord`; PaymentFinding is passed to Evidence, Verification, and Strategy.
- ContractFinding is passed to Evidence, Verification, and Strategy.
- Evidence links preserve evidence IDs, document IDs, source rows/pages, and source agent.
- Verification receives raw snapshots as well as specialist output, so it does not blindly trust an upstream status.
- Strategy receives the VerificationFinding and context, not raw ground-truth labels.
- Supervisor events preserve evidence IDs where relevant and are mirrored into the case timeline.

State is not durable: all stores are process globals. A finding cannot be overwritten across processes safely, there is no versioned run ID beyond event IDs, and concurrent workers would not share state. The frontend can access specialist results through case tabs and `/agents/{agent_name}/result`; it is not limited to a single high-level Supervisor sentence.

## 9. Evidence & Auditability

Evidence is a first-class typed object. `EvidenceCitation` includes case/document identity, page or row, extracted text, structured value, confidence, supported claim, and extraction method. EvidenceAgent adds directional links (`supports` or `contradicts`) and claim-level scores. Verification independently checks that citation text exists in the raw source and reports invalid IDs.

Audit limitations are operational rather than conceptual: evidence IDs are generated UUIDs and are not durable across a restart; there is no immutable external audit log; and some cross-document relationships depend on exact field names and keyword patterns. The user can inspect source snippets and IDs in the Evidence and Payment panels, but there is no raw document viewer or click-to-page highlight.

## 10. Verification & Financial Reasoning

The authoritative formulas are explicit:

```text
verified payment balance = invoice amount - verified payments - approved credits
verified recovery balance = invoice principal - verified payments - approved credits - verified contractual deductions
```

`VerificationAgent` checks payment arithmetic against disposition records, validates invoice/PO identity and unit pricing, evaluates delivery deductions against dates and contract thresholds, excludes unapproved credits, and sets `is_final` false when evidence is unresolved. Negative balances are clamped to zero. This is one of the strongest implemented areas.

The main limitation is coverage: Verification can only evaluate rules it recognizes in extracted text. It does not calculate interest into the recovery balance, and it does not independently model every possible delivery, quality, or dispute scenario.

## 11. Human-in-the-Loop

Human review is required when Verification is unresolved, insufficient, or non-final; when Strategy returns `human_review`; or when an unsent draft still requires approval. The recommendation UI exposes Approve, Reject, and Request Changes. The endpoint `POST /cases/{case_id}/supervisor/approval` updates `CaseState.human_approval`, lifecycle, event history, and Supervisor message.

Approval is a genuine state transition, but it is not an execution mechanism. The approved response explicitly says no external action was executed. Reject and request-revision return the case to `human_review`, but neither creates a new revision object, assigns a reviewer, or changes the recommendation. The compatibility endpoint `/api/v1/cases/{case_id}/approve` accepts an arbitrary string and only sets `human_approval`; it bypasses the typed Supervisor approval policy.

No code path sends email, WhatsApp, SMS, payment, or recovery requests automatically.

## 12. Communication Layer

Communication is intentionally lightweight. Recovery Strategy creates an email-channel draft with subject/body and `not_executed` status. After approval, the frontend offers copy, `mailto:`, and a WhatsApp URL when customer contact details are present. There is no email provider, WhatsApp Business API, Gmail API, message queue, delivery tracking, or send endpoint. This matches the requested human-controlled scope.

There is no separate Communication Agent. Draft text is deterministic apart from optional Gemini rationale rewriting.

## 13. Payment Data Flow

The executed path is:

```text
case payments.csv
  -> payment_processing.loader.load_payment_records
  -> PaymentReconciliationInput
  -> PaymentReconciliationAgent.reconcile
  -> PaymentFinding in PAYMENT_FINDINGS
  -> Evidence + Verification + Strategy
  -> GET /cases/{id}/payments/finding
  -> PaymentPanel
```

The UI exposes transaction ID, date, recorded amount, invoice reference, UTR/bank reference, status, matched amount, match confidence, reason, source row, and financial totals. This is a successful specialist-to-frontend handoff across the active corpus.

## 14. Frontend <-> Backend Integration

| View | Actual source | Assessment |
|---|---|---|
| Dashboard | `/dashboard/summary`, `/attention`, `/aging`, `/issues` | Real computed backend data |
| All Cases | `/cases` plus `/dashboard/attention` | Real case/customer data; health is derived in the browser from backend status/lifecycle |
| Agent pages | `/agents/{agent}/stats` and attention list | Real aggregate statistics; generic layout, not raw specialist detail |
| Case overview | `/cases/{id}/supervisor`, `/evidence/finding` | Real Supervisor, money-stuck, timeline, and evidence statistics |
| Payments | `/payments/finding` | Real detailed payment data |
| Contract | `/contracts/finding` | Real rule and citation data |
| Evidence | `/evidence/finding` | Real claim/link data |
| Verification | embedded Supervisor verification | Real status, conflicts, and financial state, but only a compact panel |
| Recovery Strategy | embedded Supervisor recommendation | Real recommendation and approval state; draft links are manual |
| Documents | `/documents`, document `/finding`, and case-scoped `/content` | Real manifest metadata, extraction status/snippet/citation popover, plus browser opening through an allowlisted case-owned ID |
| AI Supervisor | conversation GET/POST endpoints | Real persisted-in-process conversation; keyword-grounded or optional Gemini answer |
| Landing page | static React content | Illustrative copy and preview values, not live backend data |

The app displays all completed specialist outputs through tabs. The Documents tab now supports hover/click preview and opening the original without exposing filesystem paths. The Agent pages remain analytics summaries rather than full specialist workspaces, and evidence chips in chat are still IDs without direct page highlighting.

## 15. Dashboard Audit

Customer names do come from source case data. `services.demo._find_customer()` prioritizes invoice/PO text and the active run resolved 16 distinct buyer organizations, including `Sri Lakshmi Engineering Works Pvt Ltd`, `Chennai Precision Components Pvt Ltd`, `Skyline Auto Distributors Ltd`, and `Coastal Retail Fixtures Ltd`. It does not use the case number as the customer where a buyer is available.

Backend attention logic in `services.analytics.attention_cases()` marks a case when verification is absent, issues exist, outstanding is positive, verification is not verified/conflict-resolved, or the recommendation is human review. Healthy cases are `len(CASES) - len(attention)`, not an independent health model. Aging uses days stored in the recommendation factors and verified outstanding only. Pending approval counts every recommendation whose `CaseState.human_approval` is still null.

At the time of this audit, the live dashboard returned:

| Metric | Value |
|---|---:|
| Total cases | 16 |
| Attention cases | 13 |
| Healthy cases | 3 |
| Total invoice | Rs.12,894,500 |
| Verified paid | Rs.5,659,000 |
| Approved credits | Rs.25,000 |
| Verified outstanding | Rs.7,170,500 |
| Unresolved conflicts | 2 |
| Missing evidence items | 1 |
| Pending approval | 8 |

Pending approval now reflects cases that actually have a recommendation awaiting a decision. Settled cases resolve without creating a needless recommendation, while information-request and human-review cases stop before Strategy. These metrics are derived from the 16 active cases rather than hardcoded totals.

## 16. Dataset Audit

The repository contains 17 physical case folders, but the explicit active corpus contains 16: REC-2001 through REC-2016. `services.demo.ACTIVE_CASE_EXCLUSIONS` archives `REC-2020`; `active_case_directories()` is shared by demo discovery and the dynamic document/payment evaluators. The older `docs/dataset.md` still describes a 10-case/40-case inventory and remains stale relative to the active dataset.

Ground-truth categories show the following coverage:

- Healthy/no-payment control: REC-2001.
- Invoice/PO price mismatch: REC-2002.
- Invalid deduction below late-delivery threshold: REC-2003.
- Valid contractual deduction: REC-2004.
- Partial and ambiguous payment reconciliation: REC-2005.
- Damaged goods and unsupported/pending credit notes: REC-2006.
- Contradictory claims and deduction dispute: REC-2007.
- Duplicate-looking/unreferenced payment: REC-2008.
- Missing contract and insufficient evidence: REC-2009.
- Contract expiry and credit-note wrinkle: REC-2010.
- Fully settled cases: REC-2011 and REC-2012.
- Quality dispute: REC-2013.
- Conflicting documents/customer dispute: REC-2014.
- Approval pending: REC-2015.
- No response: REC-2016.
- Archived, inactive OCR/extraction stress fixture: REC-2020.

Active ground-truth distribution is 16 cases, 16 distinct buyer names in source documents, 8 HIGH / 5 MEDIUM / 3 LOW confidence labels, and recommended actions of COLLECT (2), REQUEST_MORE_EVIDENCE (4), NEGOTIATE (5), ESCALATE (3), and CLOSE_CASE (2). The first ten cases reuse generic communication addresses (`xyzmanufacturing.com` and `abccomponents.com`) despite distinct buyer names, so document identity is more diverse than correspondence identity.

The active dataset realistically covers healthy, overdue, partial, failed, unmatched, duplicate, late-delivery, deduction, conflict, missing-evidence, human-review, and resolved scenarios. The OCR stress fixture remains available for isolated parser testing but is not an active demo/evaluation case. Production code correctly excludes `ground_truth.json`; evaluator modules explicitly read it only for scoring.

## 17. Master Prompt vs Actual Implementation

| Intended requirement | Actual implementation | Status | Evidence |
|---|---|---|---|
| Multiple specialized AI agents | Seven named runtime components, but most decisions are deterministic | PARTIALLY IMPLEMENTED | `backend/agents/*.py` |
| Gemini integration | Optional typed extraction, summaries, and chat | PARTIALLY IMPLEMENTED | `core/gemini_client.py`, `gemini_reasoner.py` |
| Dynamic Supervisor | Repeated observe/plan loop with typed run/retry/skip/request/reconcile/verify/review/resolve actions and deterministic validation of optional Gemini proposals | IMPLEMENTED, CONSTRAINED | `agents/supervisor.py:_plan`, `_deterministic_plan`, `_route` |
| Evidence-based reasoning | Citations, links, source snapshots, evidence audit | IMPLEMENTED | `schemas/evidence.py`, `verification.py` |
| Cross-agent investigation | Findings flow Document -> Payment/Contract -> Evidence -> Verification -> Strategy | IMPLEMENTED | `SupervisorTools` methods |
| Conflict detection | Payment, contract, evidence, pricing, delivery, validity checks | IMPLEMENTED | `detect_conflicts`, `VerificationAgent` |
| Independent verification | Rechecks citations and arithmetic against raw sources | IMPLEMENTED | `VerificationAgent.verify` |
| Financial reconciliation | Decimal formulas and disposition-level checks | IMPLEMENTED | `financial_engine/calculations.py` |
| Recovery strategy | Ordered risk/evidence policy and unsent draft | IMPLEMENTED, LIMITED | `RecoveryStrategistAgent.recommend` |
| Human approval | Typed approve/reject/request-revision state/event | IMPLEMENTED, LIMITED | `apply_approval` |
| Human review | Verification and strategy gates | IMPLEMENTED | lifecycle and review flags |
| Audit trail | In-memory event/timeline with evidence IDs | IMPLEMENTED, LIMITED | `SUPERVISOR_EVENTS`, `CaseState.timeline` |
| Why-is-money-stuck | Deterministic `MoneyStuck` reason/explanation/amount/evidence IDs | IMPLEMENTED | `_decision_summary` |
| Dashboard | Backend analytics and frontend charts/tables | IMPLEMENTED, LIMITED | `services/analytics.py`, `Dashboard` |
| Receivables aging | Recommendation-factor days and verified balances | IMPLEMENTED, LIMITED | `aging_buckets` |
| Customer identification | Buyer extraction from supplied source text | IMPLEMENTED, LIMITED | `services/demo.py:_find_customer` |
| Payment visibility | Detailed transaction and reconciliation UI | IMPLEMENTED | `PaymentPanel` |
| Communication draft | Deterministic email draft, copy/mailto/WhatsApp links | IMPLEMENTED, LIMITED | `_draft`, `RecommendationPanel` |
| WhatsApp click-to-chat | Browser link only when phone is found | IMPLEMENTED, LIMITED | `main.tsx` |
| mailto | Browser email draft link | IMPLEMENTED, LIMITED | `main.tsx` |
| Dataset diversity | 16 active varied cases and distinct buyer names; one archived OCR fixture | IMPLEMENTED | `services/demo.py`, `demo_data/source/RecoverOS_Dataset` |
| Healthy cases | Two fully settled plus a control/clean set; dashboard derives 3 healthy currently | IMPLEMENTED, SEMANTICALLY LIMITED | `analytics.py` |
| UI/backend handoff | Main operational views use live API data; landing preview is static | IMPLEMENTED, LIMITED | `main.tsx`, `LandingPage.tsx` |

## 18. Feature Completion Matrix

| Area | Score | Rationale |
|---|---:|---|
| Architecture | 85% | Clear boundaries and schemas; duplicate legacy workflow and in-memory state remain |
| Agent implementation | 75% | Six substantive runtime agents plus Supervisor; no delivery specialist; decisions largely deterministic |
| Gemini integration | 62% | Real optional extraction, narrative, chat, and bounded planning; no authority over financial or consequential decisions |
| Agentic orchestration | 82% | Repeated observation/planning, typed decisions, bounded retries, skips, requests, conflict routing, verification and terminal gates |
| Evidence/auditability | 85% | Strong citation/link model and independent source checks; no durable audit store/viewer |
| Verification | 85% | Independent checks and Decimal financial state; wording/coverage is pattern-limited |
| Human-in-loop | 75% | Approval state/events and safe draft; no true execution/revision workflow |
| Frontend integration | 83% | Operational views use real APIs and documents have secure previews; generic agent pages and compact verification UI remain |
| Dataset quality | 87% | Broad, diverse 16-case active corpus completes without OCR; older dataset documentation remains stale |
| Product readiness | 72% | Stable local demo with green tests; durable persistence, auth, and production action integrations remain absent |

## 19. Top 10 Remaining Gaps

1. **CRITICAL - Process-memory state is not durable.** `services/store.py` globals lose findings, approvals, conversations, and audit events on restart. This blocks production use and reliable continuity across restarts. Major change: yes, a persistence layer.
2. **CRITICAL - There is no authentication or tenant boundary.** The local API trusts every caller and does not isolate organizations or reviewer identity. This is acceptable for the local demo but blocks production use. Major change: yes, identity and authorization.
3. **HIGH - Gemini does not drive core decisions.** All business outcomes are selected by regex/rule/policy code; Gemini mostly supplies summaries. This is safe but the product should describe itself as evidence automation with optional LLM language, or add a constrained, auditable model decision role. Major change: potentially yes.
4. **MEDIUM - The Supervisor planner is intentionally bounded.** `agents/supervisor.py` executes retry, skip, information-request, conflict, verification, resolve, and approval decisions, but Gemini can choose only among deterministic safe proposals. This is the right safety posture, though product language should avoid implying open-ended autonomy. Major change: no.
5. **HIGH - Missing specialist boundaries.** Delivery is folded into Document/Evidence/Verification, and Communication/Dispute agents do not exist despite dataset/older documentation naming them. This is a scope/claim mismatch more than a correctness bug. Major change: only if independent delegation is required.
6. **HIGH - Approval is a record, not a workflow.** `apply_approval()` changes lifecycle but rejected/request-revision cases have no revision object, assigned owner, or re-planning. The compatibility `/approve` route also accepts arbitrary decisions. Major change: moderate state/API work.
7. **MEDIUM - Dashboard aging is demo-context driven.** Demo analysis supplies a common 45-day overdue context, so aging proves the calculation path but not diverse real-world aging ingestion. Major change: no.
8. **MEDIUM - Dataset documentation is stale.** `docs/dataset.md` still describes older 10/40-case corpora instead of the explicit 16-case active corpus and archived OCR fixture. Tests and runtime are now aligned, but documentation should be consolidated. Major change: no.
9. **MEDIUM - Legacy duplicate orchestration increases maintenance risk.** `backend/workflows/supervisor.py` invokes `agents/agents.py` and a different domain model, while `main.py` uses `agents/supervisor.py`. A future change can silently update the unused path or produce inconsistent demonstrations. Major change: cleanup/clarification.
10. **LOW - Evidence navigation is still basic.** Documents can now be previewed/opened securely, but evidence IDs do not deep-link to a highlighted page/row and there is no durable audit export. Major change: no.

## 20. Competition / Demo Readiness

What a judge can see today is compelling: a fully completing 16-case active corpus, named customers, a case-level “why is the money stuck?” explanation, detailed payment reconciliation, cross-document evidence conflicts, independent verification, deterministic rupee arithmetic, secure document previews, distinct Supervisor decisions, and explicit human approval boundaries. The landing page communicates the workflow clearly and the operational dashboard is populated from backend findings.

The likely criticisms are now concentrated on production scope: Gemini is deliberately constrained, state is in memory, there is no authentication, and approval records a decision without external execution. A live demo should use REC-2005 to show a payment-confirmation request, REC-2007 for human review, REC-2004 for automatic resolution, and REC-2001 for recommendation plus approval.

## 21. Final Verdict

1. **What does Vasool Raja actually do today?** It loads raw case folders, extracts cited document facts, reconciles payments and credits, reads contract clauses, links evidence, independently verifies a recoverable balance, and prepares a conservative next-step recommendation for human review. It exposes this through a local API and React dashboard.
2. **Strongest parts:** source citations, Decimal financial controls, cross-agent schemas, independent Verification, explicit uncertainty, money-stuck explanations, detailed payment UI, and no autonomous external actions.
3. **What is genuinely AI-driven?** Optional Gemini document field extraction after citation validation, optional claim/rationale summaries, and optional open-ended Supervisor chat. The core financial and safety decisions are deterministic.
4. **What is deterministic?** Parsing/classification fallbacks, payment matching, duplicate/credit decisions, contract category rules, evidence relationships, verification, Supervisor decision summary, recovery action policy, dashboard analytics, and keyword chat.
5. **Is the Supervisor genuinely agentic?** **YES, within a constrained domain.** It repeatedly observes shared state, plans a typed next action, changes the path through retries/skips/requests/conflict handling, stops or escalates, and gates strategy behind Verification. It is not open-ended and cannot execute external recovery actions.
6. **Does Gemini meaningfully contribute?** **PARTIALLY.** It can improve extraction and language and can choose among prevalidated safe planning alternatives when configured. Removing it leaves deterministic routing, recommendations, arithmetic, verification, and approval policy intact.
7. **Does the application solve the original problem?** **For a local investigation demo, yes.** It answers why a receivable is stuck and what evidence supports the next safe step. It is not a production recovery system because persistence, identity, and execution are intentionally absent.
8. **What would impress a judge?** Evidence IDs tied to raw records, a visible conflict-to-verification path, payment/credit quarantine, conservative financial state, customer-specific cases, and human approval with no hidden send capability.
9. **What would a judge criticize?** Model influence is deliberately bounded, state is not durable, user identity is absent, and approval does not execute an external action.
10. **Three highest-impact remaining changes:** implement durable run/audit state; add authentication and tenant isolation; add a real revision/assignment workflow for rejected or change-requested recommendations.
11. **What should not be changed?** Keep deterministic Decimal arithmetic, citation validation, independent Verification, untrusted-document handling, approval-before-action, and the lightweight communication layer. Those are the most defensible parts of the product.

## 22. Recommended Next Steps

1. Document the 16-case active corpus and archived `REC-2020` fixture consistently across dataset and demo documentation.
2. Add a durable repository abstraction for cases/findings/events/approvals and an authenticated tenant boundary before claiming production readiness.
3. Preserve the explicit request/retry/skip/resolve planner actions and add assignment/revision handling around human decisions; keep execution disabled unless a separate approved adapter is deliberately added.
4. Deep-link evidence IDs to the new document preview with page/row highlighting and add an audit export.
5. Add a CI command that runs the same full tests, frontend build, and `/demo/analyze` path used for this stabilization.
