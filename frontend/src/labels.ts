/**
 * Business-language translation layer for Vasool Raja Update 1.3.
 * ALL internal enum → user-facing label conversions live here.
 * Components must import from this file rather than constructing labels inline.
 */

// ── Verification Status ──────────────────────────────────────────────────────
export const VERIFICATION_STATUS_LABEL: Record<string, string> = {
  verified: 'Verified',
  conflict_resolved: 'Issue resolved',
  human_review_required: 'Needs your review',
  insufficient_evidence: 'More information needed',
  conflict_unresolved: 'Conflict unresolved',
  not_run: 'Not yet checked',
  verification_unresolved: 'Could not verify',
};

export const VERIFICATION_STATUS_DESC: Record<string, string> = {
  verified: 'All checks passed and financials are confirmed.',
  conflict_resolved: 'A conflict was found and resolved during verification.',
  human_review_required: 'This case could not be resolved automatically — your decision is needed.',
  insufficient_evidence: 'There are not enough supporting documents to verify this case.',
  conflict_unresolved: 'Conflicting information was found and could not be resolved.',
  not_run: 'Verification has not run yet.',
  verification_unresolved: 'Verification ran but could not reach a conclusion.',
};

// ── Recovery Action ──────────────────────────────────────────────────────────
export const RECOVERY_ACTION_LABEL: Record<string, string> = {
  request_missing_document: 'Review missing document',
  reconcile_payment: 'Check unmatched payment',
  correct_invoice: 'Correct the invoice',
  friendly_reminder: 'Send payment reminder',
  payment_followup: 'Follow up for payment',
  negotiate: 'Negotiate resolution',
  dispute_resolution: 'Resolve dispute',
  request_payment_confirmation: 'Confirm payment with buyer',
  final_demand_preparation: 'Review formal demand draft',
  escalation_preparation: 'Review escalation draft',
  human_review: 'Needs your decision',
};

// ── Lifecycle ────────────────────────────────────────────────────────────────
export const LIFECYCLE_LABEL: Record<string, string> = {
  new: 'New',
  ingesting: 'Loading',
  extracting: 'Extracting',
  investigating: 'Investigating',
  verifying: 'Verifying',
  action_required: 'Action required',
  human_review: 'Waiting for review',
  approved: 'Approved',
  action_prepared: 'Ready for approval',
  resolved: 'Resolved',
  extraction_failed: 'Extraction failed',
  conflict_detected: 'Conflict detected',
  insufficient_evidence: 'Needs more information',
  verification_unresolved: 'Could not verify',
  waiting_for_information: 'Waiting for information',
  analysis_failed: 'Analysis failed',
};

// ── Health label from evidence_health percentage ──────────────────────────────
export type EvidenceStrength = 'Strong' | 'Good' | 'Limited' | 'Missing';
export function evidenceStrength(pct: number): EvidenceStrength {
  if (pct >= 80) return 'Strong';
  if (pct >= 55) return 'Good';
  if (pct >= 25) return 'Limited';
  return 'Missing';
}
export const EVIDENCE_STRENGTH_COLOR: Record<EvidenceStrength, string> = {
  Strong: '#10b981',
  Good: '#3b82f6',
  Limited: '#f59e0b',
  Missing: '#ef4444',
};

// ── Agent name → user chip ────────────────────────────────────────────────────
export const AGENT_CHIP_LABEL: Record<string, string> = {
  'Document Intelligence': 'Documents checked',
  'Payment Reconciliation': 'Payments checked',
  'Contract Intelligence': 'Contract reviewed',
  'Evidence': 'Evidence checked',
  'Verification': 'Findings verified',
  'Recovery Strategy': 'Next action prepared',
  'Recovery Strategist': 'Next action prepared',
  'Supervisor': 'Investigation complete',
};

// ── Risk ─────────────────────────────────────────────────────────────────────
export const RISK_LABEL: Record<string, string> = {
  low: 'Low',
  medium: 'Medium',
  high: 'High',
  critical: 'Critical',
};

// ── Case health (derived) ─────────────────────────────────────────────────────
export type CaseHealth = 'Healthy' | 'Needs Attention' | 'Under Review' | 'Resolved' | 'Extraction Failed' | 'OCR Required';
export function caseHealthFromStatus(
  verificationStatus: string,
  inAttentionQueue: boolean,
  lifecycle: string,
  extractionStatus = 'completed',
): CaseHealth {
  if (extractionStatus === 'ocr_unavailable' || lifecycle === 'extraction_failed' || lifecycle === 'analysis_failed') return 'Extraction Failed';
  if (extractionStatus === 'ocr_required') return 'OCR Required';
  if (lifecycle === 'approved' || lifecycle === 'resolved') return 'Resolved';
  if (verificationStatus === 'human_review_required' || lifecycle === 'human_review') return 'Under Review';
  if (inAttentionQueue) return 'Needs Attention';
  if (verificationStatus === 'verified' || verificationStatus === 'conflict_resolved') return 'Healthy';
  return 'Needs Attention';
}

export const HEALTH_COLOR: Record<CaseHealth, string> = {
  Healthy: '#10b981',
  'Needs Attention': '#f59e0b',
  'Under Review': '#7c3aed',
  Resolved: '#0ea5e9',
  'Extraction Failed': '#dc2626',
  'OCR Required': '#c2410c',
};

// ── Convenience: translate any label string ───────────────────────────────────
export function translateStatus(raw: string): string {
  return (
    VERIFICATION_STATUS_LABEL[raw] ??
    RECOVERY_ACTION_LABEL[raw] ??
    LIFECYCLE_LABEL[raw] ??
    // Fallback: convert snake_case to Title Case
    raw.replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase())
  );
}
