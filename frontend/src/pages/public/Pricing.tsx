import { Link } from "react-router";

export function Pricing() {
  return (
    <>
      <section className="container page-head">
        <h1>Pricing</h1>
        <p className="lead muted">Planned plans. Relay is not billing yet: nothing below is for sale today.</p>
      </section>
      <section className="board section">
        <div className="container split">
          <div>
            <p className="price-big">$0<small> to build and test</small></p>
            <p className="muted" style={{ marginTop: "var(--space-lg)" }}>Browser test calls, the scenario suite and every dashboard page.</p>
            <p style={{ marginTop: "var(--space-lg)" }}><Link className="btn btn--card" to="/signup">Start free</Link></p>
          </div>
          <ul className="ticks" style={{ fontSize: "var(--text-md)", gap: "var(--space-sm)" }}>
            <li>Unlimited agents and flows</li>
            <li>Built-in calendar and CRM</li>
            <li>Call traces with per-stage timing</li>
            <li>100+ simulated scenario calls</li>
            <li>Self-hosted voices on a GPU that sleeps when idle</li>
          </ul>
        </div>
      </section>
      <section className="container section">
        <div className="cards3">
          <div className="stock">
            <h2>Build</h2>
            <p className="price-big" style={{ fontSize: "var(--text-3xl)" }}>$0</p>
            <ul className="ticks"><li>Browser calls only</li><li>1 org, 3 seats</li></ul>
            <Link className="btn btn--card btn--sm" to="/signup">Start free</Link>
          </div>
          <div className="stock">
            <h2>Launch</h2>
            <p className="price-big" style={{ fontSize: "var(--text-3xl)" }}>Planned</p>
            <ul className="ticks"><li>Phone numbers and outbound calls</li><li>Speech and phone minutes passed on at cost</li><li>Campaigns and callbacks</li></ul>
            <span className="tag tag--off" style={{ justifySelf: "start" }}>Not billing yet</span>
          </div>
          <div className="stock">
            <h2>Scale</h2>
            <p className="price-big" style={{ fontSize: "var(--text-3xl)" }}>Planned</p>
            <ul className="ticks"><li>Your own GPU region</li><li>SSO and audit export</li></ul>
            <Link className="btn btn--card btn--sm" to="/docs">Read the docs</Link>
          </div>
        </div>
      </section>
    </>
  );
}
