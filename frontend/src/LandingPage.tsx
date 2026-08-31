import {Link} from 'react-router-dom';
import {AgentFlowPreview} from './AgentFlowPreview';
import './landing.css';

const PRINCIPLES = [
  {index: '01', title: 'Cited, not asserted', copy: 'Every conclusion exposes its page, clause and confidence.'},
  {index: '02', title: 'Every rupee reconciled', copy: 'Deterministic arithmetic means the AI never invents a number.'},
  {index: '03', title: 'Action stays human', copy: 'Nothing is sent, approved or executed without your decision.'},
  {index: '04', title: 'Conflicts surface early', copy: 'Invalid deductions, PO mismatches and contradictory emails are flagged.'},
] as const;

function ProductPreview() {
  return (
    <div className="product-window" aria-label="Preview of the VasoolRaja receivables workspace">
      <div className="window-bar">
        <span className="window-dots"><i/><i/><i/></span>
        <span>vasoolraja / recovery-command-center</span>
        <span className="window-secure">SECURE LOCAL</span>
      </div>
      <div className="preview-shell">
        <aside className="preview-rail">
          <div className="preview-mark" aria-hidden="true"><i>V</i><i>R</i></div>
          <i className="on"/><i/><i/><i/><i/>
        </aside>
        <div className="preview-content">
          <header>
            <span>RECEIVABLES WORKSPACE</span>
            <b><i/> SYSTEM OPERATIONAL</b>
          </header>
          <div className="preview-title">
            <div><small>EXCEPTION DESK / 30 AUG 2026</small><h3>Money that needs attention.</h3></div>
            <span>10 active cases</span>
          </div>
          <div className="preview-ledger">
            <article><span>VERIFIED OUTSTANDING</span><strong>₹6,00,000</strong><small>Across 10 receivables</small></article>
            <article><span>EVIDENCE HEALTH</span><strong>87%</strong><small>42 sources cross-checked</small></article>
            <article><span>PENDING APPROVAL</span><strong>03</strong><small>No action auto-executed</small></article>
          </div>
          <div className="preview-case">
            <div className="preview-case-head"><span>CASE FILE / REC-2004</span><b>HUMAN REVIEW</b></div>
            <div className="preview-case-body">
              <div><small>BUYER</small><strong>Aruna Industrial Works</strong><p>Unsupported logistics deduction conflicts with signed delivery proof.</p></div>
              <div className="preview-amount"><small>RECOVERABLE</small><strong>₹2,40,000</strong><span>91% verified</span></div>
            </div>
            <div className="preview-evidence"><span>✓ Invoice matched</span><span>✓ POD verified</span><span>! Deduction disputed</span></div>
          </div>
        </div>
      </div>
    </div>
  );
}

export default function LandingPage() {
  const scrollToFlow = () => document.getElementById('investigation')?.scrollIntoView({behavior: 'smooth'});

  return (
    <div className="landing-page">
      <header className="landing-nav">
        <a className="landing-wordmark" href="#top" aria-label="VasoolRaja home">
          <span className="landing-mark" aria-hidden="true"><i>V</i><i>R</i></span><b>VasoolRaja</b>
        </a>
        <nav aria-label="Landing page navigation">
          <a href="#investigation">How it works</a>
          <a href="#principles">Why VasoolRaja</a>
          <Link to="/dashboard">Dashboard</Link>
        </nav>
        <Link className="landing-button compact" to="/dashboard">Open dashboard <span>↗</span></Link>
      </header>

      <main id="top">
        <section className="hero-section">
          <div className="hero-copy">
            <div className="hero-kicker"><span>Evidence-first recovery intelligence</span><i>Built for Indian MSMEs</i></div>
            <h1>Vasool<span>Raja</span></h1>
            <p>VasoolRaja investigates why your B2B receivables are stuck, verifies what’s actually owed against real evidence, and prepares the safest recovery action for your approval — so Indian MSMEs never have to chase payments blind.</p>
            <div className="hero-actions">
              <Link className="landing-button" to="/dashboard">Open dashboard <span>→</span></Link>
              <button className="text-button" onClick={scrollToFlow}>See how it works <span>↓</span></button>
            </div>
            <div className="hero-proof">
              <div><strong>7</strong><span>specialist agents</span></div>
              <div><strong>100%</strong><span>human controlled</span></div>
              <div><strong>₹</strong><span>deterministic math</span></div>
            </div>
          </div>
          <ProductPreview/>
        </section>

        <section className="investigation-section" id="investigation">
          <div className="section-heading">
            <span className="section-number">01 / THE INVESTIGATION</span>
            <div><h2>Seven specialists.<br/><em>One defensible answer.</em></h2><p>A demo case moving through the same evidence-first protocol used in the product. No black box, no blind automation.</p></div>
          </div>
          <AgentFlowPreview/>
        </section>

        <section className="principles-section" id="principles">
          <div className="section-heading compact-heading">
            <span className="section-number">02 / THE DIFFERENCE</span>
            <div><h2>Not another accounting dashboard.</h2><p>It is an investigation desk for the money your ledger alone cannot explain.</p></div>
          </div>
          <div className="principle-grid">
            {PRINCIPLES.map(item => (
              <article key={item.index}>
                <span>{item.index}</span>
                <h3>{item.title}</h3>
                <p>{item.copy}</p>
              </article>
            ))}
          </div>
        </section>

        <section className="closing-section">
          <span>THE NEXT RECEIVABLE DOESN’T HAVE TO STAY A MYSTERY.</span>
          <h2>Know what is owed.<br/>Know why. <em>Then act.</em></h2>
          <Link className="landing-button inverse" to="/dashboard">Open the dashboard <span>→</span></Link>
        </section>
      </main>

      <footer className="landing-footer">
        <a className="landing-wordmark" href="#top"><span className="landing-mark" aria-hidden="true"><i>V</i><i>R</i></span><b>VasoolRaja</b></a>
        <p>Evidence-first AI recovery for Indian MSMEs.</p>
        <span>Human approval, always.</span>
      </footer>
    </div>
  );
}
