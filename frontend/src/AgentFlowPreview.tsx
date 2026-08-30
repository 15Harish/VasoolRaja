const STAGES = [
  {number: '01', short: 'DOC', name: 'Document Intelligence', caption: 'Reading invoices, emails and delivery proofs with source-level citations.'},
  {number: '02', short: 'CON', name: 'Contract Intelligence', caption: 'Checking payment terms, deduction rights and disputed clauses.'},
  {number: '03', short: 'PAY', name: 'Payment Reconciliation', caption: 'Matching ₹4,00,000 in payments against invoice references.'},
  {number: '04', short: 'EVD', name: 'Evidence', caption: 'Linking support, contradictions and the evidence that is still missing.'},
  {number: '05', short: 'VER', name: 'Verification', caption: 'Rechecking every rupee and claim before a recovery step is proposed.'},
  {number: '06', short: 'REC', name: 'Recovery Strategist', caption: 'Preparing the least-destructive evidence-backed recovery action.'},
  {number: '07', short: 'APR', name: 'AI Supervisor / Human Approval', caption: 'Pausing for human review. Nothing is sent without your approval.'},
] as const;

export function AgentFlowPreview() {
  return (
    <div className="flow-console" aria-label="Illustration of the seven-stage VasoolRaja investigation workflow">
      <div className="flow-console-head">
        <div>
          <span className="flow-live"><i/> DEMO SEQUENCE</span>
          <strong>CASE VR-2408 / RECOVERY INVESTIGATION</strong>
        </div>
        <span className="flow-console-meta">Evidence locked · Human controlled</span>
      </div>

      <div className="flow-track">
        {STAGES.map((stage, index) => (
          <div className="flow-stage-wrap" key={stage.number} style={{'--step': index} as React.CSSProperties}>
            <article className="flow-stage">
              <span className="flow-stage-number">{stage.number}</span>
              <span className="flow-stage-code">{stage.short}</span>
              <strong>{stage.name}</strong>
              <span className="flow-stage-state"><i/> processing</span>
            </article>
            {index < STAGES.length - 1 && <span className="flow-connector" aria-hidden="true"><i/></span>}
          </div>
        ))}
      </div>

      <div className="flow-readout" aria-live="off">
        <span className="flow-readout-label">CURRENT ACTIVITY</span>
        <div className="flow-captions">
          {STAGES.map((stage, index) => (
            <p key={stage.number} style={{'--step': index} as React.CSSProperties}>
              <span>{stage.number}</span>{stage.caption}
            </p>
          ))}
          <p className="flow-result"><span>✓</span>Verified result: <strong>₹6,00,000 recoverable</strong> — ready for human approval.</p>
        </div>
        <div className="flow-progress"><i/></div>
      </div>
    </div>
  );
}

