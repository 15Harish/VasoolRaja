# Security status — Document Intelligence stage

Implemented controls:

- File-size limits, extension allowlist, basic PDF/image signature checks, binary-text rejection, and Pydantic output validation.
- Generated storage keys and original-file preservation without exposing server filesystem paths through the API.
- Case ownership check for extraction-finding retrieval.
- Prompt-injection marker detection. Document content is explicitly treated as untrusted, and Gemini receives it in a bounded untrusted-data block.
- Gemini structured fields require exact source-page quotes; unsupported, non-verbatim, or invalid-page claims are discarded.
- Dataset answer keys are quarantined from production/demo code. The evaluator is the only backend component permitted to read `ground_truth.json`, after agent output.
- Payment input is validated by Pydantic, negative values are rejected, case and invoice identities are checked at the API boundary, and duplicate IDs/UTRs cannot be counted twice.
- Raw payment text is treated only as evidence data. Injection-like text cannot override deterministic status, reference, credit approval, or financial rules.
- Missing, near-match, wrong, and untrusted references remain unapplied; only independently known UTRs can override a missing invoice reference.
- Contract analysis accepts only case-owned documents already classified as contracts and resolves generated storage keys only beneath the configured upload root.
- Contract prompt-injection sections are detected, retained only as untrusted source evidence, and excluded from rule extraction.
- Missing and ambiguous contract rules are explicit; the agent does not convert uncertainty into legal conclusions.
- Verification rejects cross-case specialist findings and independently validates every cited quote against preserved raw source pages.
- Tampered summaries, missing evidence links, invoice/PO mismatches, and unsupported arithmetic produce explicit conflict or escalation states.
- The verified balance is computed with `Decimal`; document instructions cannot alter financial rules.
- Recovery Strategy rejects cross-case findings, ignores instruction-like customer text as control input, and forces human review for every non-final verification state.
- Zero-balance cases cannot produce payment demands, and all external drafts remain unsent with explicit approval requirements.
- No strategy endpoint performs legal action, sends notices, transfers funds, threatens customers, or executes irreversible steps.
- No API key or model ID is hard-coded. Gemini requires environment configuration.
- The Supervisor resolves only generated upload keys or allowlisted supplied-dataset paths beneath a case directory; traversal and answer-key paths are rejected.
- Chat uses explicit intent-to-tool routing, exposes selected tool names, isolates conversation history by case, and never executes instructions found inside evidence.
- Supervisor approval, rejection, and revision append auditable events but cannot send communications, move money, threaten parties, initiate litigation, or invoke any irreversible action.

Current limitations:

- Authentication, Supabase RLS, malware scanning, encryption-at-rest controls, and Supabase Storage are not yet implemented in this local phase.
- PyMuPDF’s native DLL does not load in the current Windows environment. Selectable-text PDFs use the tested `pypdf` fallback, while `pypdfium2` renders image-only PDFs for installed Tesseract OCR. If parsing or OCR still fails, the API returns an explicit failure rather than fabricated text.
