import { Link } from "react-router";

const CASES: { title: string; who: string; states: string[]; tools: string[]; after: string }[] = [
  { title: "Clinic front desk", who: "New and returning patients, after hours and at lunch.", states: ["greet", "identify", "collect", "confirm", "act", "close"], tools: ["find_contact", "check_availability", "book_slot", "transfer_to_human"], after: "text confirmation, reminder call 24 h before." },
  { title: "Salon and studio", who: "Stylist, service length and buffers matter.", states: ["greet", "identify", "collect", "confirm", "act", "close"], tools: ["check_availability", "book_slot", "reschedule_booking", "cancel_booking"], after: "text confirmation, rebook nudge later." },
  { title: "Home services", who: "Boiler, plumbing, electrical: a technician and a time window.", states: ["greet", "identify", "collect", "confirm", "act", "close"], tools: ["create_contact", "check_availability", "book_slot", "send_webhook"], after: "job sent to the dispatch system, callback if no slot." },
  { title: "Logistics follow-up", who: "The agent calls out: confirm a delivery, a pickup or a document.", states: ["greet", "identify", "collect", "close"], tools: ["find_contact", "update_contact", "schedule_callback", "send_webhook"], after: "result posted to your system, retry on no answer." },
];

export function UseCases() {
  return (
    <>
      <section className="container page-head">
        <h1>Any business that books by phone</h1>
        <p className="lead muted">Templates are starting points. Change every state and tool.</p>
      </section>
      <section className="container section" style={{ paddingTop: 0 }}>
        <div className="halves" style={{ gap: "var(--gap-columns)" }}>
          {CASES.map((c) => (
            <div className="stock" key={c.title} style={{ padding: "var(--space-lg)", display: "grid", gap: "var(--space-sm)" }}>
              <h2 className="card-title">{c.title}</h2>
              <p className="small muted">{c.who}</p>
              <div className="flow"><div className="tools">{c.states.map((s) => <span className="tag" key={s}>{s}</span>)}</div></div>
              <ul className="ticks">{c.tools.map((t) => <li key={t}><code className="mono small">{t}</code></li>)}</ul>
              <p className="small"><b>After the call:</b> {c.after}</p>
              <Link className="btn btn--card btn--sm" to="/signup" style={{ justifySelf: "start" }}>Start from a template</Link>
            </div>
          ))}
        </div>
      </section>
    </>
  );
}
