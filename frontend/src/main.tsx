import React, {FormEvent, useCallback, useEffect, useMemo, useRef, useState} from 'react';
import {createRoot} from 'react-dom/client';
import {BrowserRouter, Route, Routes} from 'react-router-dom';
import './styles.css';
import LandingPage from './LandingPage';
import {
  AGENT_CHIP_LABEL, EVIDENCE_STRENGTH_COLOR, HEALTH_COLOR, LIFECYCLE_LABEL,
  RECOVERY_ACTION_LABEL, RISK_LABEL, VERIFICATION_STATUS_LABEL,
  CaseHealth, EvidenceStrength, caseHealthFromStatus, evidenceStrength, translateStatus,
} from './labels';

const API = import.meta.env.VITE_API_BASE_URL || '/api/v1';

// ── Domain types ─────────────────────────────────────────────────────────────
type CaseItem = {case_id: string; customer: string; customer_email?: string | null; customer_phone?: string | null; documents?: unknown[]};
type AttentionCase = {
  case_id: string; customer: string; lifecycle: string; outstanding: number | null;
  days_overdue: number; risk: string; attention_reason: string; issue_count: number;
  evidence_health: number; verification_status: string; recommended_action?: string;
  what_to_do?: string; analysis_status?: string;
};
type Summary = {
  total_cases: number; attention_cases: number; healthy_cases: number;
  total_invoice: number; total_paid: number; total_credits: number;
  total_outstanding: number; unresolved_conflicts: number; missing_evidence: number;
  pending_approval: number;
};
type Aging = {bucket: string; case_count: number; amount: number};
type Issue = {label: string; count: number};
type EventItem = {event_id: string; event_type: string; agent: string; lifecycle: string; message: string; evidence_ids: string[]; created_at: string};
type Structured = {
  answer: string; summary: string;
  answer_type?: string;
  agent_checks?: string[];
  key_findings: string[]; financial_breakdown: Record<string, string>;
  evidence: string[]; risks: string[]; recommended_action?: string;
  next_steps: string[]; source_agents: string[]; confidence: number;
};
type Message = {message_id: string; role: 'user'|'assistant'; content: string; tools_used: string[]; evidence_ids: string[]; structured_response?: Structured; created_at: string};
type Verification = {status: string; human_review_required: boolean; unresolved_conflicts: string[]; missing_evidence: string[]; financial_state?: {invoice_principal: number; verified_payments: number; approved_credits: number; verified_contractual_deductions: number; verified_outstanding: number; is_final: boolean}};
type RecoveryDraft = {channel: string; subject: string; body: string; requires_human_approval: boolean; execution_status: string};
type Recommendation = {primary_action: string; rationale: string; confidence: number; evidence_ids: string[]; draft?: RecoveryDraft | null};
type Run = {
  case_id: string; customer_name?: string; customer_email?: string | null; customer_phone?: string | null;
  lifecycle: string; route: string[]; tools_used: string[]; events: EventItem[];
  verification?: Verification; recommendation?: Recommendation; supervisor_message: string;
  decision?: {next_action: string; target_agent?: string};
  what_we_know?: string[]; what_is_missing?: string[]; blocking_issues?: string[];
  money_stuck?: {primary_reason: string; explanation: string; amount_at_risk: number; evidence_ids: string[]; confidence: number};
  human_review_required?: boolean; consequential_action_executed?: boolean;
};
type EvidenceClaim = {claim_id: string; claim: string; status: string; evidence_strength: string; support_score: number; contradiction_score: number; supporting_evidence: {evidence_id: string; document_name: string; extracted_text: string}[]; contradicting_evidence: {evidence_id: string; document_name: string; extracted_text: string}[]; missing_evidence: string[]; reasoning: string};
type EvidenceFinding = {statistics: Record<string, number|Record<string, number>>; findings: EvidenceClaim[]; confidence: number; requires_review: boolean};
type DatasetAnalysis = {total_cases: number; completed_cases: number; failed_cases: number; analysis_complete: boolean; errors: string[]};
type EvidenceCitation = {evidence_id: string; document_name: string; extracted_text: string; row?: number; page?: number; section?: string; confidence: number};
type DocumentItem = {
  id: string; name: string; size: number;
  metadata?: {source?: string; corpus?: string; relative_path?: string; mime_type?: string};
};
type DocumentPreview = {
  document_type: string; extraction_status: string; extraction_method: string;
  evidence: EvidenceCitation[]; missing_fields: string[];
};
type PaymentDisposition = {
  payment_id: string; decision: string; recorded_amount: number; applied_amount: number;
  payment_date?: string; invoice_reference?: string; bank_reference?: string;
  source_document_name?: string; source_row?: number; source_status?: string;
  match_confidence: number; reason: string; evidence_ids: string[];
};
type PaymentFinding = {
  case_id: string; invoice_number: string; reconciliation_status: string;
  payments: PaymentDisposition[]; credits: {credit_id: string; decision: string; recorded_amount: number; applied_amount: number; reason: string; evidence_ids: string[]}[];
  financial_summary: {invoice_amount: number; verified_payments: number; approved_credits: number; unapplied_payments: number; failed_payments: number; duplicate_payments: number; verified_outstanding: number};
  evidence: EvidenceCitation[]; unresolved_issues: string[]; semantic_summary?: string; calculation_formula: string;
};
type ContractRule = {category: string; status: string; interpretation: string; structured_value?: string; confidence: number; evidence_ids: string[]; ambiguity_reason?: string};
type ContractFinding = {
  case_id: string; analysis_status: string; contract_references: string[]; rules: ContractRule[];
  evidence: EvidenceCitation[]; missing_categories: string[]; unresolved_issues: string[];
  semantic_summary?: string; disclaimer: string;
};

const AGENTS = [['document','Document Intelligence'],['payment','Payment Reconciliation'],['contract','Contract Intelligence'],['evidence','Evidence'],['verification','Verification'],['recovery','Recovery Strategist'],['supervisor','AI Supervisor']] as const;

// ── Utilities ─────────────────────────────────────────────────────────────────
async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API}${path}`, init);
  if (!response.ok) {const body = await response.json().catch(() => ({})); throw new Error(body.detail || `Request failed (${response.status})`)}
  return response.json();
}
const money = (value?: number|string|null) => value == null ? '—' : new Intl.NumberFormat('en-IN', {style: 'currency', currency: 'INR', maximumFractionDigits: 0}).format(Number(value));
const pct = (value?: number) => `${Math.round((value || 0) * (value != null && value <= 1 ? 100 : 1))}%`;
const title = (value?: string) => (value || 'Not available').replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase());

// ── Base UI components ────────────────────────────────────────────────────────
function Icon({name}: {name: string}) {
  const paths: Record<string, string> = {
    dashboard: 'M3 3h7v7H3zM14 3h7v4h-7zM14 11h7v10h-7zM3 14h7v7H3z',
    cases: 'M4 5h16v15H4zM8 5V3h8v2M8 10h8M8 14h5',
    agent: 'M12 3a3 3 0 1 0 0 6 3 3 0 0 0 0-6ZM5 20c0-4 3-7 7-7s7 3 7 7M4 11h3M17 11h3',
    chat: 'M4 4h16v12H8l-4 4zM8 8h8M8 12h5',
    check: 'M20 6L9 17l-5-5',
    info: 'M12 16v-4M12 8h.01',
  };
  return <svg viewBox="0 0 24 24" aria-hidden="true"><path d={paths[name] || paths.agent}/></svg>;
}

function RiskBadge({value}: {value?: string}) {
  const v = value?.toLowerCase() || '';
  const label = RISK_LABEL[v] || title(value);
  return <span className={`badge risk-${v}`}>{label}</span>;
}

function StatusBadge({value}: {value?: string}) {
  const v = value?.toLowerCase() || '';
  const label = VERIFICATION_STATUS_LABEL[v] || translateStatus(v);
  return <span className={`badge status-${v}`}>{label}</span>;
}

function HealthBadge({health}: {health: CaseHealth}) {
  return <span className="health-badge" style={{background: HEALTH_COLOR[health] + '22', color: HEALTH_COLOR[health], borderColor: HEALTH_COLOR[health] + '55'}}>{health}</span>;
}

function EvidencePill({pctValue}: {pctValue: number}) {
  const label: EvidenceStrength = evidenceStrength(pctValue);
  const color = EVIDENCE_STRENGTH_COLOR[label];
  return (
    <div className="evidence-pill">
      <span style={{color, fontWeight: 700}}>{label}</span>
      <small style={{color: '#8898b0'}}>{pctValue}%</small>
    </div>
  );
}

function Donut({values, centerLabel}: {values: {label: string; value: number; color: string}[]; centerLabel: string}) {
  const total = values.reduce((s, i) => s + i.value, 0) || 1;
  let cursor = 0;
  const stops = values.map(i => {const start = cursor; cursor += i.value / total * 100; return `${i.color} ${start}% ${cursor}%`});
  return (
    <div className="donut-wrap">
      <div className="donut" style={{background: `conic-gradient(${stops.join(',') || '#e7edf5 0 100%'})`}}>
        <div><strong>{values.reduce((s, v) => s + v.value, 0)}</strong><span>{centerLabel}</span></div>
      </div>
      <div className="legend">{values.map(i => <span key={i.label}><i style={{background: i.color}}/>{i.label}<b>{i.value}</b></span>)}</div>
    </div>
  );
}

function Bars({items, valueKey = 'count'}: {items: Record<string, any>[]; valueKey?: string}) {
  const max = Math.max(1, ...items.map(i => Number(i[valueKey] || i.value || 0)));
  return (
    <div className="bars">
      {items.map((i, index) => {
        const value = Number(i[valueKey] ?? i.value ?? 0);
        return (
          <div className="bar-row" key={i.label || i.bucket || index}>
            <span>{i.label || i.bucket}</span>
            <div><i style={{width: `${value / max * 100}%`}}/></div>
            <b>{valueKey === 'amount' ? money(value) : value}</b>
          </div>
        );
      })}
    </div>
  );
}

function Empty({children}: {children: React.ReactNode}) {
  return (
    <div className="empty-state">
      <span>✓</span><h3>All clear</h3><p>{children}</p>
    </div>
  );
}

// ── Shell ─────────────────────────────────────────────────────────────────────
function Shell({page, setPage, children}: {page: string; setPage: (v: string) => void; children: React.ReactNode}) {
  const nav = (path: string) => (event: React.MouseEvent) => {event.preventDefault(); window.location.hash = path; setPage(path)};
  return (
    <div className="app-shell">
      <aside className="sidebar">
        <a className="brand" href="/" aria-label="Back to VasoolRaja home"><div className="brand-mark" aria-hidden="true"><i>V</i><i>R</i></div><span><b>Vasool Raja</b><small>Recovery intelligence</small></span></a>
        <nav>
          <a className={page === '/dashboard' ? 'active' : ''} href="#/dashboard" onClick={nav('/dashboard')}><Icon name="dashboard"/>Dashboard</a>
          <a className={page === '/cases' ? 'active' : ''} href="#/cases" onClick={nav('/cases')}><Icon name="cases"/>All Cases</a>
          <p>AI agents</p>
          {AGENTS.slice(0, 6).map(([key, label]) => (
            <a className={page === `/agents/${key}` ? 'active' : ''} href={`#/agents/${key}`} onClick={nav(`/agents/${key}`)} key={key}>
              <Icon name="agent"/>{label}
            </a>
          ))}
          <p>Workspace</p>
          <a className={page === '/supervisor' ? 'active' : ''} href="#/supervisor" onClick={nav('/supervisor')}><Icon name="chat"/>AI Supervisor</a>
        </nav>
        <div className="system"><i/>System operational<small>Local secure workspace</small></div>
      </aside>
      <div className="page">
        <header className="topbar">
          <span className="crumb">Receivables workspace</span>
          <div className="top-actions">
            <span className="live"><i/>Live</span>
            <div className="avatar">AR</div>
          </div>
        </header>
        {children}
      </div>
    </div>
  );
}

// ── KPI + Card helpers ────────────────────────────────────────────────────────
function Kpi({label, value, note, tone = 'navy'}: {label: string; value: string; note: string; tone?: string}) {
  return <article className={`kpi ${tone}`}><span>{label}</span><strong>{value}</strong><small>{note}</small></article>;
}
function CardHead({title: heading, meta}: {title: string; meta: string}) {
  return (
    <div className="card-head">
      <div><h2>{heading}</h2><p>{meta}</p></div>
    </div>
  );
}
function PageHead({eyebrow, heading, sub, action}: {eyebrow: string; heading: string; sub: string; action?: React.ReactNode}) {
  return (
    <header className="page-head">
      <div><span>{eyebrow}</span><h1>{heading}</h1><p>{sub}</p></div>
      {action && <div className="page-action">{action}</div>}
    </header>
  );
}
function PageError({text}: {text: string}) {
  return <main className="content"><div className="alert error"><b>Unable to load this view.</b> {text}</div></main>;
}
function agentDescription(agent: string) {
  return ({
    document: 'Document classification, extraction quality, missing fields, and source confidence.',
    payment: 'Verified payments, unmatched transactions, duplicates, credits, and unresolved value.',
    contract: 'Commercial clauses, deduction rights, ambiguities, missing terms, and conflicts.',
    evidence: 'Supporting and contradicting evidence linked across documents and specialist claims.',
    verification: 'Independent evidence checks, conflict decisions, and verified financial state.',
    recovery: 'Safe next actions, risk-aware recommendations, and pending human approvals.',
    supervisor: 'Seven-agent orchestration and structured user-facing case intelligence.',
  } as Record<string, string>)[agent] || '';
}

// ── Dashboard ─────────────────────────────────────────────────────────────────
function Dashboard({refreshToken, onOpenCase}: {refreshToken: number; onOpenCase: (id: string) => void}) {
  const [summary, setSummary] = useState<Summary | null>(null);
  const [attention, setAttention] = useState<AttentionCase[]>([]);
  const [aging, setAging] = useState<Aging[]>([]);
  const [issues, setIssues] = useState<Issue[]>([]);
  const [error, setError] = useState('');
  const [expandedReason, setExpandedReason] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    Promise.all([
      api<Summary>('/dashboard/summary', {signal: controller.signal}),
      api<AttentionCase[]>('/dashboard/attention', {signal: controller.signal}),
      api<Aging[]>('/dashboard/aging', {signal: controller.signal}),
      api<Issue[]>('/dashboard/issues', {signal: controller.signal}),
    ]).then(([a, b, c, d]) => {setSummary(a); setAttention(b); setAging(c); setIssues(d); setError('')})
      .catch(e => {if (e.name !== 'AbortError') setError(e.message)});
    return () => controller.abort();
  }, [refreshToken]);

  if (error) return <PageError text={error}/>;

  return (
    <main className="content">
      <PageHead
        eyebrow="Portfolio"
        heading="Receivables requiring attention"
        sub="These cases need your attention because of payment issues, missing evidence, disputes or recovery risk."
      />
      <section className="kpi-grid">
        <Kpi
          label="Verified Amount to Recover"
          value={money(summary?.total_outstanding)}
          note={`${summary?.attention_cases || 0} cases need attention`}
          tone="blue"
        />
        <Kpi
          label="Total Receivables Checked"
          value={money(summary?.total_invoice)}
          note={`${summary?.total_cases || 0} cases in portfolio`}
        />
        <Kpi
          label="Issues Still Unresolved"
          value={String(summary?.unresolved_conflicts || 0)}
          note={`${summary?.missing_evidence || 0} missing or unclear evidence`}
          tone={(summary?.unresolved_conflicts || 0) > 0 ? 'amber' : 'green'}
        />
        <Kpi
          label="Waiting for Your Approval"
          value={String(summary?.pending_approval || 0)}
          note="Cases where your decision is required"
          tone="violet"
        />
      </section>

      <section className="visual-grid">
        <article className="card chart-card">
          <CardHead title="Receivables aging" meta="Verified amount to recover by overdue period"/>
          <Bars items={aging} valueKey="amount"/>
        </article>
        <article className="card chart-card">
          <CardHead title="Issue distribution" meta="Types of issues found across all cases"/>
          {issues.length
            ? <Donut
                values={issues.map((i, index) => ({label: i.label, value: i.count, color: ['#2563eb','#f59e0b','#ef4444','#7c3aed','#0ea5e9'][index % 5]}))}
                centerLabel="issues"
              />
            : <Empty>No investigation issues detected.</Empty>
          }
        </article>
      </section>

      <section className="card table-card">
        <CardHead title="Attention queue" meta="Only cases requiring investigation or action"/>
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>Case</th>
                <th>Customer</th>
                <th>Why It Needs Attention</th>
                <th>Amount to Recover</th>
                <th>Evidence</th>
                <th>Risk</th>
                <th>What to Do</th>
              </tr>
            </thead>
            <tbody>
              {attention.map(i => {
                const reasonKey = i.case_id;
                const isExpanded = expandedReason === reasonKey;
                return (
                  <tr key={i.case_id} onClick={() => onOpenCase(i.case_id)} tabIndex={0}>
                    <td>
                      <b className="case-link">{i.customer || i.case_id}</b>
                      <small className="case-sub-id">{i.case_id}</small>
                    </td>
                    <td>{i.customer}</td>
                    <td>
                      <div className="reason-cell">
                        <span className="issue-dot"/>
                        <span className="reason-text">{i.attention_reason}</span>
                        {i.issue_count > 1 && (
                          <button
                            className="details-toggle"
                            onClick={e => {e.stopPropagation(); setExpandedReason(isExpanded ? null : reasonKey)}}
                          >
                            {isExpanded ? 'Hide' : `+${i.issue_count - 1} more`}
                          </button>
                        )}
                      </div>
                      {isExpanded && (
                        <div className="reason-detail" onClick={e => e.stopPropagation()}>
                          <small><b>Verification status:</b> {VERIFICATION_STATUS_LABEL[i.verification_status] || translateStatus(i.verification_status)}</small>
                          <small><b>Days overdue:</b> {i.days_overdue}</small>
                          <small><b>Total issues:</b> {i.issue_count}</small>
                        </div>
                      )}
                    </td>
                    <td className="numeric">{money(i.outstanding)}</td>
                    <td><EvidencePill pctValue={i.evidence_health}/></td>
                    <td><RiskBadge value={i.risk}/></td>
                    <td>
                      <span className="what-to-do">{i.what_to_do || (RECOVERY_ACTION_LABEL[i.recommended_action || '']) || 'Review case'}</span>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        {!attention.length && <Empty>Everything looks healthy. No receivables currently require investigation.</Empty>}
      </section>
    </main>
  );
}

// ── All Cases ─────────────────────────────────────────────────────────────────
function AllCases({cases, onOpenCase}: {cases: CaseItem[]; onOpenCase: (id: string) => void}) {
  const [query, setQuery] = useState('');
  const [filter, setFilter] = useState<'All' | CaseHealth>('All');
  const [attentionIds, setAttentionIds] = useState<Set<string>>(new Set());
  const [verificationMap, setVerificationMap] = useState<Record<string, {status: string; lifecycle: string; analysisStatus?: string; invoice: number | null; outstanding: number | null}>>({});

  useEffect(() => {
    api<AttentionCase[]>('/dashboard/attention').then(data => {
      setAttentionIds(new Set(data.map(i => i.case_id)));
      const map: Record<string, {status: string; lifecycle: string; analysisStatus?: string; invoice: number | null; outstanding: number | null}> = {};
      data.forEach(i => {map[i.case_id] = {status: i.verification_status, lifecycle: i.lifecycle, analysisStatus: i.analysis_status, invoice: i.outstanding, outstanding: i.outstanding}});
      setVerificationMap(map);
    }).catch(() => {});
  }, []);

  const withHealth = useMemo(() => cases.map(c => {
    const info = verificationMap[c.case_id];
    const health = caseHealthFromStatus(info?.status || 'not_run', attentionIds.has(c.case_id), info?.lifecycle || 'new', info?.analysisStatus);
    return {...c, health, outstanding: info?.outstanding ?? null};
  }), [cases, attentionIds, verificationMap]);

  const visible = useMemo(() => withHealth.filter(i => {
    const matchesQuery = `${i.case_id} ${i.customer}`.toLowerCase().includes(query.toLowerCase());
    const matchesFilter = filter === 'All' || i.health === filter;
    return matchesQuery && matchesFilter;
  }), [withHealth, query, filter]);

  const HEALTH_FILTERS: (CaseHealth | 'All')[] = ['All', 'Healthy', 'Needs Attention', 'Under Review', 'Extraction Failed', 'OCR Required', 'Resolved'];

  return (
    <main className="content">
      <PageHead
        eyebrow="Portfolio"
        heading="All Cases"
        sub="Your complete receivables portfolio. Use filters to focus on what needs action."
        action={<input className="search" value={query} onChange={e => setQuery(e.target.value)} placeholder="Search cases…"/>}
      />
      <div className="filter-tabs">
        {HEALTH_FILTERS.map(f => (
          <button key={f} className={filter === f ? 'active' : ''} onClick={() => setFilter(f as typeof filter)}>
            {f}
            <span className="filter-count">{f === 'All' ? withHealth.length : withHealth.filter(c => c.health === f).length}</span>
          </button>
        ))}
      </div>
      <section className="card table-card">
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>Case</th>
                <th>Customer</th>
                <th>Amount to Recover</th>
                <th>Health</th>
                <th>Status</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {visible.map(i => (
                <tr key={i.case_id}>
                  <td><b>{i.case_id}</b></td>
                  <td>{i.customer}</td>
                  <td className="numeric">{money(i.outstanding)}</td>
                  <td><HealthBadge health={i.health}/></td>
                  <td><StatusBadge value={verificationMap[i.case_id]?.status || 'not_run'}/></td>
                  <td><button className="link-button" onClick={() => onOpenCase(i.case_id)}>Open case →</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {!visible.length && <Empty>No cases match your current filter.</Empty>}
      </section>
    </main>
  );
}

// ── Agent Page ────────────────────────────────────────────────────────────────
function AgentPage({agent}: {agent: string}) {
  const [stats, setStats] = useState<Record<string, any> | null>(null);
  const [attention, setAttention] = useState<AttentionCase[]>([]);
  const [error, setError] = useState('');

  useEffect(() => {
    const controller = new AbortController();
    Promise.all([
      api<Record<string, any>>(`/agents/${agent}/stats`, {signal: controller.signal}),
      api<AttentionCase[]>('/dashboard/attention', {signal: controller.signal}),
    ]).then(([s, a]) => {setStats(s); setAttention(a)}).catch(e => {if (e.name !== 'AbortError') setError(e.message)});
    return () => controller.abort();
  }, [agent]);

  const label = AGENTS.find(i => i[0] === agent)?.[1] || title(agent);
  if (error) return <PageError text={error}/>;

  const distribution = (stats?.distribution || stats?.decisions || stats?.statuses || stats?.claims || stats?.actions || {}) as Record<string, number>;
  const entries = Object.entries(distribution).map(([name, value]) => ({label: translateStatus(name), value: Number(value)}));
  const top = Object.entries(stats || {}).filter(([, value]) => typeof value === 'number').slice(0, 4);

  // Filter attention cases relevant to this agent
  const relevantAttention = attention.filter(c => {
    if (agent === 'payment') return c.attention_reason.toLowerCase().includes('payment') || c.recommended_action?.includes('payment') || c.recommended_action?.includes('reconcile');
    if (agent === 'contract') return c.attention_reason.toLowerCase().includes('contract') || c.attention_reason.toLowerCase().includes('deduction');
    if (agent === 'evidence') return c.evidence_health < 60 || c.attention_reason.toLowerCase().includes('evidence') || c.attention_reason.toLowerCase().includes('document');
    if (agent === 'verification') return c.verification_status !== 'verified' && c.verification_status !== 'conflict_resolved';
    if (agent === 'recovery') return !!c.recommended_action;
    return true;
  }).slice(0, 5);

  return (
    <main className="content">
      <PageHead eyebrow="Specialist intelligence" heading={`${label} Agent`} sub={agentDescription(agent)}/>
      <section className="kpi-grid compact">
        {top.map(([name, value], index) => (
          <Kpi key={name} label={translateStatus(name)} value={name.includes('amount') ? money(value as number) : String(value)} note="Computed from current findings" tone={['blue','green','amber','violet'][index]}/>
        ))}
      </section>
      <section className="visual-grid">
        <article className="card chart-card">
          <CardHead title={`${label} results`} meta="Current result distribution"/>
          {entries.length
            ? <Donut values={entries.map((i, index) => ({...i, color: ['#2563eb','#10b981','#f59e0b','#ef4444','#7c3aed','#0ea5e9'][index % 6]}))} centerLabel="results"/>
            : <Empty>Run an investigation to populate agent analytics.</Empty>
          }
        </article>
        <article className="card chart-card">
          <CardHead title="Distribution" meta="Computed backend statistics"/>
          {entries.length ? <Bars items={entries}/> : <Empty>No findings are available yet.</Empty>}
        </article>
      </section>
      {relevantAttention.length > 0 && (
        <section className="card table-card agent-attention">
          <CardHead title="Cases needing attention" meta={`Cases where the ${label} agent flagged an issue`}/>
          <div className="table-scroll">
            <table>
              <thead><tr><th>Case</th><th>Customer</th><th>Why It Needs Attention</th><th>Amount to Recover</th><th>Evidence</th><th>Risk</th></tr></thead>
              <tbody>
                {relevantAttention.map(i => (
                  <tr key={i.case_id}>
                    <td><b className="case-link">{i.case_id}</b></td>
                    <td>{i.customer}</td>
                    <td><span className="issue-dot"/> {i.attention_reason}</td>
                    <td className="numeric">{money(i.outstanding)}</td>
                    <td><EvidencePill pctValue={i.evidence_health}/></td>
                    <td><RiskBadge value={i.risk}/></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
      {agent === 'evidence' && <EvidenceExplainer/>}
    </main>
  );
}

function EvidenceExplainer() {
  return (
    <section className="card relationship">
      <CardHead title="Evidence relationship model" meta="Evidence links claims; Verification decides truth"/>
      <div className="relationship-flow">
        <div className="node claim">Claim</div>
        <div className="connector"/>
        <div className="branches">
          <div className="node support">Supporting evidence</div>
          <div className="node contradict">Contradicting evidence</div>
        </div>
        <div className="connector"/>
        <div className="node verify">Independent Verification</div>
      </div>
    </section>
  );
}

// ── Case Workspace ────────────────────────────────────────────────────────────
function CaseWorkspace({caseId, customer, onRefresh}: {caseId: string; customer?: string; onRefresh: () => void}) {
  const [run, setRun] = useState<Run | null>(null);
  const [evidence, setEvidence] = useState<EvidenceFinding | null>(null);
  const [payment, setPayment] = useState<PaymentFinding | null>(null);
  const [contract, setContract] = useState<ContractFinding | null>(null);
  const [documents, setDocuments] = useState<DocumentItem[]>([]);
  const [busy, setBusy] = useState(false);
  const [approvalBusy, setApprovalBusy] = useState(false);
  const [error, setError] = useState('');
  const [tab, setTab] = useState('overview');

  const load = useCallback(async () => {
    const [a, b, c, d, e] = await Promise.allSettled([
      api<Run>(`/cases/${caseId}/supervisor`),
      api<EvidenceFinding>(`/cases/${caseId}/evidence/finding`),
      api<PaymentFinding>(`/cases/${caseId}/payments/finding`),
      api<ContractFinding>(`/cases/${caseId}/contracts/finding`),
      api<DocumentItem[]>(`/cases/${caseId}/documents`),
    ]);
    setRun(a.status === 'fulfilled' ? a.value : null);
    setEvidence(b.status === 'fulfilled' ? b.value : null);
    setPayment(c.status === 'fulfilled' ? c.value : null);
    setContract(d.status === 'fulfilled' ? d.value : null);
    setDocuments(e.status === 'fulfilled' ? e.value : []);
  }, [caseId]);

  useEffect(() => {void load()}, [load]);

  const investigate = async () => {
    setBusy(true); setError('');
    try {
      const result = await api<Run>(`/cases/${caseId}/investigate`, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({days_overdue: 45})});
      setRun(result);
      await load();
      onRefresh();
    } catch (e) {setError((e as Error).message)} finally {setBusy(false)}
  };

  const decideRecommendation = async (decision: 'approved'|'rejected'|'request_revision') => {
    setApprovalBusy(true); setError('');
    try {
      const result = await api<Run>(`/cases/${caseId}/supervisor/approval`, {
        method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({decision}),
      });
      setRun(result);
      onRefresh();
    } catch (e) {setError((e as Error).message)} finally {setApprovalBusy(false)}
  };

  const financial = run?.verification?.financial_state;

  return (
    <main className="content">
      <PageHead
        eyebrow={`Case workspace · ${caseId}`}
        heading={customer || run?.customer_name || 'Unknown Customer'}
        sub="Financial state, evidence, verification, and recovery action in one review surface."
        action={<button onClick={investigate} disabled={busy}>{busy ? 'Investigating…' : run ? 'Refresh investigation' : 'Start investigation'}</button>}
      />
      {error && <div className="alert error">{error}</div>}
      <section className="kpi-grid">
        <Kpi label="Original Invoice" value={money(financial?.invoice_principal)} note="Evidence-backed principal"/>
        <Kpi label="Verified Payments" value={money(financial?.verified_payments)} note="Matched and confirmed" tone="green"/>
        <Kpi label="Approved Credits" value={money(financial?.approved_credits)} note="Applied credit notes" tone="violet"/>
        <Kpi label="Verified Amount to Recover" value={money(financial?.verified_outstanding)} note={financial?.is_final ? 'Final state' : 'Review required'} tone="blue"/>
      </section>
      <div className="tabs">
        {['overview','payments','contract','evidence','verification','recommendation','documents','ai supervisor'].map(i => (
          <button className={tab === i ? 'active' : ''} onClick={() => setTab(i)} key={i}>{title(i)}</button>
        ))}
      </div>
      <section className="case-grid">
        <article className="card case-main">
          {tab === 'overview' && <CaseOverview run={run} evidence={evidence}/>}
          {tab === 'payments' && <PaymentPanel finding={payment} supervisor={run}/>}
          {tab === 'contract' && <ContractPanel finding={contract}/>}
          {tab === 'evidence' && <EvidenceClaims evidence={evidence}/>}
          {tab === 'verification' && <VerificationPanel finding={run?.verification}/>}
          {tab === 'recommendation' && <RecommendationPanel recommendation={run?.recommendation} run={run} busy={approvalBusy} onDecision={decideRecommendation} onOpenTab={setTab}/>}
          {tab === 'documents' && <DocumentsPanel caseId={caseId} documents={documents}/>}
          {tab === 'ai supervisor' && <SupervisorChat caseId={caseId}/>}
        </article>
        <aside className="card compact-flow">
          <CardHead title="Checks completed" meta="Investigation progress"/>
          {['Document Intelligence','Payment Reconciliation','Contract Intelligence','Evidence','Verification','Recovery Strategy','Supervisor'].map(name => (
            <div key={name}>
              <span>{AGENT_CHIP_LABEL[name] || name}</span>
              <b className={run?.events.some(e => e.agent === name) ? 'done' : ''}>{run?.events.some(e => e.agent === name) ? '✓' : '—'}</b>
            </div>
          ))}
        </aside>
      </section>
    </main>
  );
}

function CaseOverview({run, evidence}: {run: Run | null; evidence: EvidenceFinding | null}) {
  const stats = evidence?.statistics || {};
  return (
    <>
      <CardHead title="Case outcome" meta={run?.supervisor_message || 'Investigation has not run'}/>
      {run?.money_stuck && (
        <section className="money-stuck-card">
          <div className="money-stuck-label"><span>WHY IS THE MONEY STUCK?</span><StatusBadge value={run.money_stuck.primary_reason}/></div>
          <div className="money-stuck-body">
            <div><strong>{money(run.money_stuck.amount_at_risk)}</strong><small>amount at risk</small></div>
            <p>{run.money_stuck.explanation}</p>
          </div>
          <footer><span>{pct(run.money_stuck.confidence)} confidence</span><span>{run.money_stuck.evidence_ids.length} evidence references</span><b>Next: {translateStatus(run.decision?.next_action || 'human_review')}</b></footer>
        </section>
      )}
      <div className="score-grid">
        <div><strong>{pct(evidence?.confidence)}</strong><span>Evidence confidence</span></div>
        <div><strong>{Number(stats['conflicting_claims'] || 0) + Number(stats['contradicted_claims'] || 0)}</strong><span>Evidence conflicts</span></div>
        <div><strong>{Number(stats['missing_evidence_claims'] || 0)}</strong><span>Missing evidence</span></div>
        <div><strong>{VERIFICATION_STATUS_LABEL[run?.verification?.status || ''] || '—'}</strong><span>Verification</span></div>
      </div>
      <h3 className="minor-title">Latest investigation</h3>
      {run
        ? <div className="event-list">{run.events.slice(-6).map(i => <div key={i.event_id}><i/><span><b>{AGENT_CHIP_LABEL[i.agent] || i.agent}</b>{i.message}</span></div>)}</div>
        : <Empty>Start an investigation to calculate the business outcome.</Empty>
      }
      <small className="muted">Route: {run?.route.join(' → ') || 'Not started'}</small>
    </>
  );
}

function EvidenceClaims({evidence}: {evidence: EvidenceFinding | null}) {
  const STATUS_LABEL: Record<string, string> = {
    supported: 'Supported', contradicted: 'Contradicted', conflicting: 'Conflicting',
    ambiguous: 'Needs clarification', missing_evidence: 'Missing evidence',
  };
  if (!evidence) return <Empty>Run the case investigation to build its evidence map.</Empty>;
  return (
    <>
      <CardHead title="Evidence analysis" meta={`${evidence.findings.length} claims cross-referenced`}/>
      <div className="claims">
        {evidence.findings.map(claim => (
          <details key={claim.claim_id} className={`claim-row ${claim.status}`}>
            <summary>
              <span>
                <span className={`badge status-${claim.status}`}>{STATUS_LABEL[claim.status] || translateStatus(claim.status)}</span>
                <b>{claim.claim}</b>
              </span>
              <span className="scores">Support {pct(claim.support_score)} · Contradiction {pct(claim.contradiction_score)}</span>
            </summary>
            <p>{claim.reasoning}</p>
            <div className="evidence-columns">
              <div>
                <h4>Supporting evidence</h4>
                {claim.supporting_evidence.map(link => <article key={link.evidence_id}><b>{link.document_name}</b><p>{link.extracted_text}</p><small>{link.evidence_id}</small></article>)}
                {!claim.supporting_evidence.length && <small>None linked</small>}
              </div>
              <div>
                <h4>Contradicting evidence</h4>
                {claim.contradicting_evidence.map(link => <article key={link.evidence_id}><b>{link.document_name}</b><p>{link.extracted_text}</p><small>{link.evidence_id}</small></article>)}
                {!claim.contradicting_evidence.length && <small>None linked</small>}
              </div>
            </div>
          </details>
        ))}
      </div>
    </>
  );
}

function VerificationPanel({finding}: {finding?: Verification}) {
  if (!finding) return <Empty>Verification has not run.</Empty>;
  const statusLabel = VERIFICATION_STATUS_LABEL[finding.status] || translateStatus(finding.status);
  const reviewLabel = finding.human_review_required ? 'Your review is required' : 'Checks completed automatically';
  const CONFLICT_LABELS: Record<string, string> = {
    missing_evidence: 'Supporting document is missing',
    conflict_unresolved: 'Conflicting information needs review',
    human_review_required: 'Your decision is needed',
    insufficient_evidence: 'More information is needed',
    ambiguous_payment: 'Payment could not be matched confidently',
    payment_mismatch: 'Payment records do not match',
    unsupported_deduction: 'Buyer deduction is not supported by evidence',
    verification_required: 'AI is checking conflicting information',
  };
  const translateConflict = (s: string) => {
    const lower = s.toLowerCase().replace(/\s+/g, '_');
    for (const [k, v] of Object.entries(CONFLICT_LABELS)) {if (lower.includes(k)) return v}
    return s;
  };
  return (
    <>
      <CardHead title="Verification results" meta="Independent checks on all evidence and calculations"/>
      <div className="callout">
        <StatusBadge value={finding.status}/>
        <b>{reviewLabel}</b>
      </div>
      {finding.unresolved_conflicts.map(i => <p className="finding" key={i}>⚠ {translateConflict(i)}</p>)}
      {finding.missing_evidence.map(i => <p className="finding finding-missing" key={i}>? {i}</p>)}
    </>
  );
}

function RecommendationPanel({recommendation, run, busy, onDecision, onOpenTab}: {
  recommendation?: Recommendation; run: Run | null; busy: boolean;
  onDecision: (decision: 'approved'|'rejected'|'request_revision') => void;
  onOpenTab: (tab: string) => void;
}) {
  const [copied, setCopied] = useState(false);
  if (!recommendation) return <Empty>No recovery recommendation is available.</Empty>;
  const actionLabel = RECOVERY_ACTION_LABEL[recommendation.primary_action] || translateStatus(recommendation.primary_action);
  const approved = run?.lifecycle === 'approved';
  const verification = run?.verification;
  const financial = verification?.financial_state;
  const reviewRequired = Boolean(verification?.human_review_required || run?.human_review_required || run?.decision?.next_action === 'HUMAN_REVIEW');
  const missing = [...new Set([...(verification?.missing_evidence || []), ...(run?.what_is_missing || [])])];
  const conflicts = [...new Set([...(verification?.unresolved_conflicts || []), ...(run?.blocking_issues || [])])];
  const plainReason = (value: string) => {
    const text = value.toLowerCase();
    if (text.includes('payment') && (text.includes('unapplied') || text.includes('unmatched') || text.includes('reference'))) return 'A completed payment still needs to be matched to this invoice.';
    if (text.includes('deduction')) return 'A buyer deduction needs supporting evidence before the balance can be finalized.';
    if (text.includes('delivery')) return 'The delivery records do not yet fully support the claimed outcome.';
    if (text.includes('contract')) return 'The contract terms need to be checked against the claimed adjustment.';
    if (text.includes('invoice') && text.includes('principal')) return 'The invoice amount could not be confirmed from the available records.';
    if (text.includes('purchase order')) return 'The purchase order needed to confirm the invoice is missing.';
    return value.replace(/^(missing_evidence|conflicting|contradicted|ambiguous):\s*/i, '').replace(/_/g, ' ');
  };
  const reasons = [...new Set([...conflicts, ...missing].map(plainReason))];
  const recommendationText = reviewRequired
    ? (missing.length ? 'Obtain the missing information before continuing.' : conflicts.length ? 'Review the conflicting evidence before contacting the customer.' : 'Review the case before taking the next recovery step.')
    : `RecoverOS recommends ${actionLabel.toLowerCase()}.`;
  const nextActionText = missing.length ? 'Request the missing document or information.' : conflicts.length ? 'Review the supporting evidence and confirm the correct balance.' : recommendation.rationale;
  const draft = recommendation.draft;
  const message = draft ? `${draft.subject}\n\n${draft.body}` : '';
  const copyDraft = async () => {
    if (!message) return;
    try { await navigator.clipboard.writeText(message); setCopied(true); }
    catch { setCopied(false); }
  };
  const mailto = draft && run?.customer_email
    ? `mailto:${run.customer_email}?subject=${encodeURIComponent(draft.subject)}&body=${encodeURIComponent(draft.body)}`
    : undefined;
  const whatsapp = draft && run?.customer_phone
    ? `https://wa.me/${run.customer_phone.replace(/\D/g, '')}?text=${encodeURIComponent(message)}`
    : undefined;
  return (
    <>
      <CardHead title="Recommended next step" meta="All consequential actions require your approval before anything is sent"/>
      {reviewRequired && !approved && (
        <section className="human-review-summary">
          <div className="review-summary-heading"><span className="rec-eyebrow">What happened?</span><h3>RecoverOS needs your review before it can safely continue.</h3></div>
          <p>{missing.length ? 'RecoverOS needs more information before it can safely determine the next recovery step.' : 'RecoverOS found conflicting information and cannot safely determine the final amount to recover yet.'}</p>
          {reasons.length > 0 && <div className="review-reasons"><b>Why does this need your attention?</b><ul>{reasons.map(reason => <li key={reason}>{reason}</li>)}</ul></div>}
          {financial && <div className="review-balance"><div><span>Invoice amount</span><b>{money(financial.invoice_principal)}</b></div><div><span>Verified paid</span><b>{money(financial.verified_payments)}</b></div><div><span>{financial.is_final ? 'Verified outstanding' : 'Current verified balance — not final'}</span><b>{money(financial.verified_outstanding)}</b></div></div>}
          <div className="review-recommendation"><b>What does RecoverOS recommend?</b><p>{recommendationText}</p></div>
          <div className="review-next"><b>What can I do now?</b><p>{nextActionText}</p><div className="review-actions">
            {missing.length > 0 && <button className="revise-btn" onClick={() => onOpenTab('documents')}>Review missing documents</button>}
            {conflicts.some(item => item.toLowerCase().includes('payment')) && <button className="revise-btn" onClick={() => onOpenTab('payments')}>Confirm payment</button>}
            {conflicts.length > 0 && <button className="revise-btn" onClick={() => onOpenTab('evidence')}>Review conflicting evidence</button>}
          </div></div>
          <small className="manual-safety-note">Nothing will be sent automatically while this case is under review.</small>
        </section>
      )}
      <div className={`recommendation-box ${approved ? 'is-approved' : ''}`}>
        <span className="rec-eyebrow">Recommended action</span>
        <h2>{actionLabel}</h2>
        <p>{recommendation.rationale}</p>
        <div className="confidence"><i style={{width: `${recommendation.confidence * 100}%`}}/></div>
        <small className="approval-status">{approved ? 'Your approval has been recorded. No external message was sent automatically.' : 'Review the recommendation below, then approve it if you agree with the next step.'}</small>
        <small>{pct(recommendation.confidence)} confidence · Awaiting your approval</small>
        {!approved ? <>
          <button className="approve-btn primary-approval-btn" disabled={busy} onClick={() => onDecision('approved')}>{busy ? 'Saving...' : 'Approve recommendation'}</button>
          <div className="approval-actions legacy-approval-actions">
          <button className="approve-btn" disabled={busy} onClick={() => onDecision('approved')}>{busy ? 'Saving…' : 'Approve'}</button>
          <button className="reject-btn" disabled={busy} onClick={() => onDecision('rejected')}>Reject</button>
          <button className="revise-btn" disabled={busy} onClick={() => onDecision('request_revision')}>Request Changes</button>
        </div></> : (
          <div className="manual-action-card">
            <b>Recommendation approved</b>
            <p>Your approval has been recorded. No external message was sent automatically.</p>
            <b>Approved — choose the manual next step</b>
            {draft ? <>
              <p>This is a prepared draft only. Nothing has been sent.</p>
              <div className="draft-preview"><strong>{draft.subject}</strong><pre>{draft.body}</pre></div>
              <div className="approval-actions">
                <button className="approve-btn" onClick={() => void copyDraft()}>{copied ? 'Copied' : 'Copy message'}</button>
                {mailto && <a className="manual-link" href={mailto}>Open email draft</a>}
                {whatsapp && <a className="manual-link" href={whatsapp} target="_blank" rel="noreferrer">Open WhatsApp</a>}
              </div>
              {!mailto && !whatsapp && <small>No buyer contact detail was found in the supplied case documents.</small>}
            </> : <p>No outreach draft is appropriate for this resolution. The approval was recorded and no external action was taken.</p>}
          </div>
        )}
      </div>
    </>
  );
}

function PaymentPanel({finding, supervisor}: {finding: PaymentFinding | null; supervisor: Run | null}) {
  if (!finding) return <Empty>Payment reconciliation has not run for this case.</Empty>;
  const summary = finding.financial_summary;
  const evidenceById = new Map(finding.evidence.map(item => [item.evidence_id, item]));
  return (
    <>
      <CardHead title="Payment intelligence" meta={finding.semantic_summary || `Reconciliation for invoice ${finding.invoice_number}`}/>
      <div className="specialist-summary-grid">
        <div><span>Invoice amount</span><strong>{money(summary.invoice_amount)}</strong></div>
        <div><span>Verified paid</span><strong>{money(summary.verified_payments)}</strong></div>
        <div><span>Unapplied</span><strong>{money(summary.unapplied_payments)}</strong></div>
        <div className="emphasis"><span>Verified outstanding</span><strong>{money(summary.verified_outstanding)}</strong></div>
      </div>
      <div className="calculation-strip">
        <span>{money(summary.invoice_amount)} invoice</span><b>−</b>
        <span>{money(summary.verified_payments)} verified payment</span><b>−</b>
        <span>{money(summary.approved_credits)} credits</span><b>=</b>
        <strong>{money(summary.verified_outstanding)} outstanding</strong>
      </div>
      <h3 className="minor-title">Payment transactions</h3>
      {finding.payments.length ? (
        <div className="transaction-list">
          {finding.payments.map(item => {
            const source = item.evidence_ids.map(id => evidenceById.get(id)).find(Boolean);
            return (
              <article key={item.payment_id} className="transaction-card">
                <div className="transaction-head">
                  <div><small>PAYMENT ID</small><strong>{item.payment_id}</strong></div>
                  <StatusBadge value={item.decision}/>
                  <div className="transaction-amount"><small>RECORDED</small><strong>{money(item.recorded_amount)}</strong></div>
                </div>
                <dl>
                  <div><dt>Date</dt><dd>{item.payment_date || 'Not supplied'}</dd></div>
                  <div><dt>Invoice reference</dt><dd>{item.invoice_reference || 'Missing'}</dd></div>
                  <div><dt>UTR / bank reference</dt><dd>{item.bank_reference || 'Missing'}</dd></div>
                  <div><dt>Source status</dt><dd>{item.source_status || 'Not supplied'}</dd></div>
                  <div><dt>Matched amount</dt><dd>{money(item.applied_amount)}</dd></div>
                  <div><dt>Match confidence</dt><dd>{pct(item.match_confidence)}</dd></div>
                </dl>
                <p>{item.reason}</p>
                {source && <small className="source-citation">{source.document_name}{source.row ? ` · row ${source.row}` : ''} · {source.evidence_id}</small>}
              </article>
            );
          })}
        </div>
      ) : <Empty>No payment transaction was supplied. The full invoice remains unreconciled.</Empty>}
      {finding.unresolved_issues.map(issue => <p className="finding" key={issue}>⚠ {issue}</p>)}
      {supervisor && <div className="supervisor-decision-strip"><span>Supervisor status</span><b>{translateStatus(supervisor.lifecycle)}</b><p>{supervisor.supervisor_message}</p></div>}
    </>
  );
}

function ContractPanel({finding}: {finding: ContractFinding | null}) {
  if (!finding) return <Empty>Contract intelligence has not run for this case.</Empty>;
  const activeRules = finding.rules.filter(rule => rule.status !== 'not_found');
  return (
    <>
      <CardHead title="Contract intelligence" meta={finding.semantic_summary || 'Clause-level commercial reading with source evidence'}/>
      <div className="contract-status-line"><StatusBadge value={finding.analysis_status}/><span>{activeRules.length} relevant rules found</span><span>{finding.unresolved_issues.length} unresolved questions</span></div>
      <div className="contract-rule-list">
        {activeRules.map(rule => (
          <article key={rule.category}>
            <div className="contract-rule-head"><div><small>COMMERCIAL RULE</small><h3>{translateStatus(rule.category)}</h3></div><StatusBadge value={rule.status}/></div>
            {rule.structured_value && <strong className="rule-value">{rule.structured_value}</strong>}
            <p>{rule.interpretation}</p>
            {rule.ambiguity_reason && <p className="rule-ambiguity">Needs clarification: {rule.ambiguity_reason}</p>}
            <div className="rule-footer"><span>{pct(rule.confidence)} confidence</span><span>{rule.evidence_ids.length ? rule.evidence_ids.join(', ') : 'No supporting citation'}</span></div>
          </article>
        ))}
      </div>
      {!activeRules.length && <Empty>No governing contract clauses were found in the supplied documents.</Empty>}
      {finding.unresolved_issues.map(issue => <p className="finding" key={issue}>⚠ {issue}</p>)}
      {finding.missing_categories.length > 0 && <p className="prose"><b>Not found:</b> {finding.missing_categories.map(translateStatus).join(', ')}</p>}
      <small className="muted">{finding.disclaimer}</small>
    </>
  );
}

function DocumentsPanel({caseId, documents}: {caseId: string; documents: DocumentItem[]}) {
  const [selected, setSelected] = useState<string | null>(null);
  const [previews, setPreviews] = useState<Record<string, DocumentPreview | null>>({});
  const [loading, setLoading] = useState<string | null>(null);

  const loadPreview = async (document: DocumentItem) => {
    if (document.id in previews || loading === document.id) return;
    setLoading(document.id);
    try {
      const finding = await api<DocumentPreview>(`/cases/${caseId}/documents/${encodeURIComponent(document.id)}/finding`);
      setPreviews(current => ({...current, [document.id]: finding}));
    } catch {
      setPreviews(current => ({...current, [document.id]: null}));
    } finally {
      setLoading(current => current === document.id ? null : current);
    }
  };

  return (
    <>
      <CardHead title="Source documents" meta={`${documents.length} original files retained for this case`}/>
      <div className="document-list">
        {documents.map(document => {
          const preview = previews[document.id];
          const citation = preview?.evidence?.[0];
          const pageCount = preview?.evidence?.reduce((maximum, item) => Math.max(maximum, item.page || 0), 0) || 0;
          const contentUrl = `${API}/cases/${encodeURIComponent(caseId)}/documents/${encodeURIComponent(document.id)}/content`;
          return (
            <article
              className={selected === document.id ? 'preview-open' : ''}
              key={document.id}
              onMouseEnter={() => void loadPreview(document)}
            >
              <button
                className="document-summary"
                type="button"
                aria-expanded={selected === document.id}
                onClick={() => {setSelected(selected === document.id ? null : document.id); void loadPreview(document)}}
              >
                <span className="document-type">{document.name.split('.').pop()?.toUpperCase() || 'FILE'}</span>
                <span><strong>{document.name}</strong><small>Click or hover for a quick preview</small></span>
                <span>{document.size ? `${Math.max(1, Math.round(document.size / 1024))} KB` : '—'}</span>
              </button>
              <div className="document-popover" role="dialog" aria-label={`${document.name} preview`}>
                <div className="document-preview-head"><strong>{document.name}</strong><StatusBadge value={preview?.extraction_status || (loading === document.id ? 'loading' : 'metadata only')}/></div>
                <dl>
                  <div><dt>Type</dt><dd>{title(preview?.document_type || document.name.split('.').pop())}</dd></div>
                  <div><dt>Source</dt><dd>{document.metadata?.source === 'supplied_dataset' ? 'Supplied case document' : 'Uploaded document'}</dd></div>
                  <div><dt>Pages found</dt><dd>{pageCount || 'Not available'}</dd></div>
                  <div><dt>Extraction</dt><dd>{translateStatus(preview?.extraction_status || 'Not analyzed')}</dd></div>
                </dl>
                <p>{citation?.extracted_text || (preview === null ? 'No extracted preview is available. You can still open the original document.' : 'Loading extracted text and citation details…')}</p>
                {citation && <small>Citation {citation.evidence_id}{citation.page ? ` · page ${citation.page}` : citation.row ? ` · row ${citation.row}` : ''}</small>}
                <a className="document-open" href={contentUrl} target="_blank" rel="noreferrer" onClick={event => event.stopPropagation()}>Open document</a>
              </div>
            </article>
          );
        })}
      </div>
      {!documents.length && <Empty>No source documents are attached.</Empty>}
    </>
  );
}

// ── Supervisor Cards ──────────────────────────────────────────────────────────

/** Full Investigation Summary Card — rendered when user asks to "investigate" */
function InvestigationSummaryCard({data, onAction}: {data: Structured; onAction: (text: string) => void}) {
  const checks = data.agent_checks || [];
  const fb = data.financial_breakdown || {};
  const invoice = Number(fb.invoice || 0);
  const paid = Number(fb.verified_payments || 0);
  const credits = Number(fb.valid_credits || fb.contractual_deductions || 0);
  const outstanding = Number(fb.outstanding || 0);
  const confidencePct = Math.round((data.confidence || 0) * 100);
  const recLabel = data.recommended_action ? (RECOVERY_ACTION_LABEL[data.recommended_action] || translateStatus(data.recommended_action)) : null;

  return (
    <div className="inv-card">
      <div className="inv-header">
        <span className="inv-status-icon">✓</span>
        <div>
          <h3>Investigation complete</h3>
          <p>All required checks finished.</p>
        </div>
      </div>

      {checks.length > 0 && (
        <div className="inv-chips">
          {checks.map(name => (
            <span key={name} className="inv-chip">
              <span className="inv-chip-check">✓</span>
              {AGENT_CHIP_LABEL[name] || name}
            </span>
          ))}
        </div>
      )}

      {(invoice > 0 || paid > 0 || outstanding > 0) && (
        <div className="inv-financials">
          <div className="inv-fin-row">
            <div className="inv-fin-cell">
              <span>Original invoice</span>
              <strong>{money(invoice)}</strong>
            </div>
            <div className="inv-fin-cell">
              <span>Payments received</span>
              <strong className="paid">{money(paid)}</strong>
            </div>
            {credits > 0 && (
              <div className="inv-fin-cell">
                <span>Valid credits</span>
                <strong>{money(credits)}</strong>
              </div>
            )}
            <div className="inv-fin-cell highlight">
              <span>Verified amount to recover</span>
              <strong className="recover">{money(outstanding)}</strong>
            </div>
          </div>
        </div>
      )}

      {recLabel && (
        <div className="inv-rec">
          <span className="inv-rec-label">Recommended next step</span>
          <p>{recLabel}</p>
          <small>Human approval required before any action is taken</small>
        </div>
      )}

      {confidencePct > 0 && (
        <div className="inv-confidence">
          <span>Confidence</span>
          <div className="inv-conf-bar"><i style={{width: `${confidencePct}%`}}/></div>
          <b>{confidencePct}%</b>
        </div>
      )}

      {data.answer && (
        <div className="inv-why">
          <span>Why</span>
          <p>{data.answer}</p>
        </div>
      )}

      <div className="inv-actions">
        {data.evidence.length > 0 && <button className="inv-action-btn" onClick={() => onAction('Show me the evidence')}>View Evidence</button>}
        <button className="inv-action-btn" onClick={() => onAction('Give me the full analysis')}>Full Analysis</button>
        {recLabel && <button className="inv-action-btn primary" onClick={() => onAction('What should I do next?')}>Review Recommendation</button>}
      </div>
    </div>
  );
}

/** Financial summary card — rendered for "how much is outstanding?" style questions */
function FinancialSummaryCard({data}: {data: Structured}) {
  const fb = data.financial_breakdown || {};
  const rows: {label: string; value: string; sub?: boolean; separator?: boolean}[] = [];
  if (fb.invoice) rows.push({label: 'Original invoice', value: money(fb.invoice)});
  if (fb.verified_payments) rows.push({label: 'Payments received', value: `−${money(fb.verified_payments)}`, sub: true});
  if (fb.valid_credits || fb.contractual_deductions) rows.push({label: 'Approved credits', value: `−${money(fb.valid_credits || fb.contractual_deductions)}`, sub: true});
  if (fb.outstanding) rows.push({label: 'Verified amount to recover', value: money(fb.outstanding), separator: true});

  if (rows.length === 0) return <p className="message-prose">{data.answer}</p>;

  return (
    <div className="fin-card">
      <div className="fin-header">
        <span>Verified amount to recover</span>
        <strong>{money(fb.outstanding)}</strong>
      </div>
      <div className="fin-breakdown">
        {rows.map((row, i) => (
          <div key={i} className={`fin-row ${row.sub ? 'sub' : ''} ${row.separator ? 'separator' : ''}`}>
            <span>{row.label}</span>
            <b>{row.value}</b>
          </div>
        ))}
      </div>
      {data.answer && <p className="fin-note">{data.answer}</p>}
    </div>
  );
}

/** Evidence summary card */
function EvidenceSummaryCard({data}: {data: Structured}) {
  return (
    <div className="ev-card">
      <div className="ev-header">
        <span>What supports this?</span>
        <span className="ev-strength">Evidence {pct(data.confidence)} confidence</span>
      </div>
      {data.evidence.length > 0 && (
        <div className="ev-items">
          {data.evidence.slice(0, 6).map(id => (
            <div key={id} className="ev-item">
              <span className="ev-check">✓</span>
              <span>{id}</span>
            </div>
          ))}
        </div>
      )}
      <p className="ev-body">{data.answer}</p>
    </div>
  );
}

/** Conflict summary card */
function ConflictSummaryCard({data}: {data: Structured}) {
  return (
    <div className="conflict-card">
      <div className="conflict-header">
        <span className="conflict-icon">⚠</span>
        <span>Issue found</span>
      </div>
      <p className="conflict-body">{data.answer}</p>
      {data.risks.length > 0 && (
        <div className="conflict-risks">
          {data.risks.map((r, i) => <p key={i} className="conflict-risk">• {r}</p>)}
        </div>
      )}
    </div>
  );
}

/** Recommendation card */
function RecommendationCard({data}: {data: Structured}) {
  const recLabel = data.recommended_action ? (RECOVERY_ACTION_LABEL[data.recommended_action] || translateStatus(data.recommended_action)) : null;
  return (
    <div className="rec-card">
      <div className="rec-header">
        <span>Recommended next step</span>
        {recLabel && <strong>{recLabel}</strong>}
      </div>
      <p className="rec-body">{data.answer}</p>
      {data.next_steps.length > 0 && (
        <div className="rec-steps">
          {data.next_steps.map((s, i) => <p key={i}>→ {s}</p>)}
        </div>
      )}
      <div className="rec-approval-note">
        <span>⚠ Human approval is required before any formal action is taken</span>
      </div>
      <div className="inv-actions">
        <button className="inv-action-btn primary">Review Draft</button>
      </div>
    </div>
  );
}

/** Dispatcher: picks the right card based on answer_type */
function SupervisorMessageRenderer({value, onAction}: {value: Structured; onAction: (text: string) => void}) {
  const type = value.answer_type || 'TEXT';
  const hasMeaningfulFinancials = Object.keys(value.financial_breakdown || {}).length > 0;

  if (type === 'INVESTIGATION_SUMMARY' && value.agent_checks && value.agent_checks.length > 0) {
    return <InvestigationSummaryCard data={value} onAction={onAction}/>;
  }
  if (type === 'FINANCIAL_SUMMARY' && hasMeaningfulFinancials) {
    return <FinancialSummaryCard data={value}/>;
  }
  if (type === 'EVIDENCE_SUMMARY') {
    return <EvidenceSummaryCard data={value}/>;
  }
  if (type === 'CONFLICT_SUMMARY') {
    return <ConflictSummaryCard data={value}/>;
  }
  if (type === 'RECOMMENDATION') {
    return <RecommendationCard data={value}/>;
  }
  // TEXT fallback — keep it simple
  return (
    <div className="text-response">
      <p className="message-prose">{value.answer}</p>
      {hasMeaningfulFinancials && (
        <div className="financial-breakdown">
          {Object.entries(value.financial_breakdown).map(([name, amount]) => (
            <div key={name}><span>{translateStatus(name)}</span><b>{money(amount)}</b></div>
          ))}
        </div>
      )}
      {value.next_steps.length > 0 && (
        <div className="response-section">
          <b>Next step</b>
          {value.next_steps.map(i => <p key={i}>{i}</p>)}
        </div>
      )}
      <small className="response-meta">Sources: {value.source_agents.map(translateStatus).join(', ')} · {pct(value.confidence)} confidence</small>
    </div>
  );
}

// ── Supervisor Page + Chat ─────────────────────────────────────────────────────
function SupervisorPage({cases}: {cases: CaseItem[]}) {
  const [caseId, setCaseId] = useState(cases[0]?.case_id || '');
  useEffect(() => {if (!caseId && cases[0]) setCaseId(cases[0].case_id)}, [cases, caseId]);
  return (
    <main className="content supervisor-page">
      <PageHead
        eyebrow="AI workspace"
        heading="AI Supervisor"
        sub="Ask direct case questions. The Supervisor gives you structured, evidence-backed answers."
        action={
          <select value={caseId} onChange={e => setCaseId(e.target.value)}>
            <option value="">Select case</option>
            {cases.map(i => <option value={i.case_id} key={i.case_id}>{i.customer || i.case_id} · {i.case_id}</option>)}
          </select>
        }
      />
      {caseId ? <SupervisorChat caseId={caseId} full/> : <Empty>Select a case to start a grounded conversation.</Empty>}
    </main>
  );
}

function SupervisorChat({caseId, full = false}: {caseId: string; full?: boolean}) {
  const [messages, setMessages] = useState<Message[]>([]);
  const [question, setQuestion] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const endRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const controller = new AbortController();
    api<Message[]>(`/cases/${caseId}/supervisor/conversation`, {signal: controller.signal})
      .then(setMessages).catch(e => {if (e.name !== 'AbortError') setError(e.message)});
    return () => controller.abort();
  }, [caseId]);

  useEffect(() => {void endRef.current?.scrollIntoView({behavior: 'smooth'})}, [messages]);

  const send = async (text = question) => {
    if (!text.trim() || busy) return;
    setBusy(true); setQuestion('');
    try {
      const response = await api<{conversation: Message[]}>(`/cases/${caseId}/supervisor/chat`, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({message: text.trim()}),
      });
      setMessages(response.conversation);
      setError('');
    } catch (e) {setError((e as Error).message); setQuestion(text)} finally {setBusy(false)}
  };

  const SUGGESTED = [
    'Investigate this case for me',
    'How much money is still outstanding?',
    'What evidence do we have?',
    'What should I do next?',
    'What is the recommended action?',
  ];

  return (
    <section className={`supervisor-workspace ${full ? 'full' : ''}`}>
      <aside className="prompt-panel">
        <h3>Suggested questions</h3>
        {SUGGESTED.map(text => (
          <button key={text} onClick={() => send(text)}>{text}<span>→</span></button>
        ))}
        <div className="guardrail">
          <b>Human-controlled</b>
          <p>The Supervisor can analyse and prepare. It cannot execute recovery actions — your approval is always required.</p>
        </div>
      </aside>
      <div className="chat-panel">
        <div className="chat-head">
          <span className="ai-mark">AI</span>
          <div>
            <b>Vasool Raja Supervisor</b>
            <small><i/>Grounded in case {caseId}</small>
          </div>
        </div>
        <div className="messages">
          {!messages.length && (
            <div className="welcome">
              <span className="ai-mark large">AI</span>
              <h2>How can I help with this receivable?</h2>
              <p>Ask me to investigate this case, explain the financials, show you the evidence, or recommend what to do next.</p>
            </div>
          )}
          {messages.map(m => (
            <div className={`message ${m.role}`} key={m.message_id}>
              <div className="message-label">{m.role === 'assistant' ? 'AI Supervisor' : 'You'}</div>
              {m.role === 'assistant' && m.structured_response
                ? <SupervisorMessageRenderer value={m.structured_response} onAction={text => send(text)}/>
                : <p className="message-prose">{m.content}</p>
              }
              {m.evidence_ids.length > 0 && (
                <div className="chips">
                  {m.evidence_ids.map(id => <button key={id}>{id}</button>)}
                </div>
              )}
            </div>
          ))}
          {busy && <div className="message assistant typing"><i/><i/><i/></div>}
          <div ref={endRef}/>
        </div>
        {error && <div className="alert error">{error}</div>}
        <form onSubmit={(e: FormEvent) => {e.preventDefault(); void send()}}>
          <textarea
            value={question}
            onChange={e => setQuestion(e.target.value)}
            onKeyDown={e => {if (e.key === 'Enter' && !e.shiftKey) {e.preventDefault(); void send()}}}
            placeholder="Ask a question about this case…"
          />
          <button disabled={!question.trim() || busy}>Send ↑</button>
          <small>Answers are evidence-grounded. Review before acting.</small>
        </form>
      </div>
    </section>
  );
}

// ── App root ──────────────────────────────────────────────────────────────────
function App() {
  const [page, setPage] = useState(window.location.hash.slice(1) || '/dashboard');
  const [cases, setCases] = useState<CaseItem[]>([]);
  const [refreshToken, setRefreshToken] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    const change = () => setPage(window.location.hash.slice(1) || '/dashboard');
    window.addEventListener('hashchange', change);
    return () => window.removeEventListener('hashchange', change);
  }, []);

  useEffect(() => {
    let cancelled = false;
    const load = async () => {
      try {
        const analysis = await api<DatasetAnalysis>('/demo/analyze', {method: 'POST'});
        if (!analysis.completed_cases) throw new Error(`AI analysis could not complete any supplied case. ${analysis.errors.join(' ')}`);
        const values = await api<CaseItem[]>('/cases');
        if (!cancelled) {setCases(values); setRefreshToken(v => v + 1)}
      } catch (e) {if (!cancelled) setError((e as Error).message)} finally {if (!cancelled) setLoading(false)}
    };
    void load();
    return () => {cancelled = true};
  }, []);

  const openCase = (id: string) => {window.location.hash = `/cases/${id}`; setPage(`/cases/${id}`)};

  let view: React.ReactNode;
  if (loading) view = (
    <main className="content">
      <div className="loading">
        <b>AI is investigating all supplied cases…</b>
        <span>Document, payment, contract, evidence, verification, and recovery analysis will appear automatically.</span>
      </div>
    </main>
  );
  else if (error) view = <PageError text={error}/>;
  else if (page === '/dashboard') view = <Dashboard refreshToken={refreshToken} onOpenCase={openCase}/>;
  else if (page === '/cases') view = <AllCases cases={cases} onOpenCase={openCase}/>;
  else if (page.startsWith('/agents/')) view = <AgentPage agent={page.split('/')[2]}/>;
  else if (page === '/supervisor') view = <SupervisorPage cases={cases}/>;
  else if (page.startsWith('/cases/')) {
    const caseId = decodeURIComponent(page.split('/')[2]);
    view = <CaseWorkspace caseId={caseId} customer={cases.find(item => item.case_id === caseId)?.customer} onRefresh={() => setRefreshToken(v => v + 1)}/>;
  }
  else view = <Dashboard refreshToken={refreshToken} onOpenCase={openCase}/>;

  return <Shell page={page} setPage={setPage}>{view}</Shell>;
}

createRoot(document.getElementById('root')!).render(
  <BrowserRouter>
    <Routes>
      <Route path="/" element={<LandingPage/>}/>
      <Route path="/dashboard/*" element={<App/>}/>
      <Route path="/about" element={<LandingPage/>}/>
    </Routes>
  </BrowserRouter>,
);
