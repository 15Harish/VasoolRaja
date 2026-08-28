# Agent contracts
All six agents receive validated `CaseState` and return updated typed state. Agents must attach evidence, never infer unsupported facts, and cannot execute consequential activity. The payment agent delegates arithmetic only to `financial_engine`.
