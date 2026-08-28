# Architecture
React/Vite calls FastAPI. The Supervisor conditionally invokes document, payment, and contract analysis, detects contradictions, invokes Verification only when needed, and then calls Recovery Strategy. Timeline data is persisted with CaseState for UI display. Exact monetary calculations are deterministic Python.
