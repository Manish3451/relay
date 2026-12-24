const CURL = `# schedule a call for Friday 10:00 (send due_at in UTC)
curl -X POST "$RELAY_URL/v1/scheduled-calls" \\
  -H "Authorization: Bearer rk_live_xxx" \\
  -H "Content-Type: application/json" \\
  -d '{"agent_id": "<agent id>",
       "contact_id": "<contact id>",
       "due_at": "2027-01-08T15:00:00Z",
       "purpose": "confirm boiler visit"}'

# outside calling hours in the contact's zone → 409 blocked,
# or add "next_allowed": true to move it to the next allowed time`;

const WEBHOOK = `POST <your url>
X-Relay-Signature: t=1767225600,v1=<hex hmac_sha256(secret, "t.body")>

{"id": "<event id>", "event": "booking.created",
 "created_at": "2027-01-07T15:10:00Z", "org_id": "<org id>",
 "data": {"booking_id": "<id>", "starts_at": "2027-01-07T21:30:00Z",
          "service": "Boiler check", "contact_phone": "+15550142277"}}`;

const ENDPOINTS: [string, string, string][] = [
  ["GET POST", "/v1/agents", "list and create agents"],
  ["POST", "/v1/agents/{id}/publish", "freeze a draft into a version"],
  ["POST", "/v1/calls/outbound", "the agent calls someone now (compliance checked at dial time)"],
  ["GET", "/v1/calls/{id}", "transcript, tool runs, per-turn timing"],
  ["GET POST", "/v1/scheduled-calls", "one-off scheduled calls"],
  ["GET POST", "/v1/call-rules", "recurring rules (RRULE)"],
  ["GET POST", "/v1/campaigns", "contact list, window, retries"],
  ["GET", "/v1/calendar/availability", "open slots for a service"],
  ["GET POST", "/v1/bookings", "bookings; refused if they overlap"],
  ["GET POST", "/v1/contacts", "the CRM, with consent and do-not-call"],
  ["POST", "/v1/evals/run", "run the simulated scenario suite"],
  ["GET", "/v1/analytics", "the dashboard numbers"],
];

export function Docs() {
  return (
    <>
      <section className="container page-head">
        <h1>API overview</h1>
        <p className="lead muted">Every dashboard action is an API call. The full, generated reference is at <a href="/api/docs">/api/docs</a>.</p>
      </section>
      <section className="container section" style={{ paddingTop: 0 }}>
        <div className="split" style={{ alignItems: "start" }}>
          <div style={{ display: "grid", gap: "var(--space-lg)" }}>
            <h2>Authentication</h2>
            <p>Send <code className="mono">Authorization: Bearer rk_live_…</code>. Keys are shown once, stored as a hash, and can be revoked in Settings.</p>
            <h2>Organisations</h2>
            <p>A key belongs to one organisation. Logged-in dashboard calls pick the organisation with <code className="mono">X-Org-Id</code>.</p>
            <h2>Errors</h2>
            <p>Every error has the same shape: <code className="mono">{`{"error": {"code", "message"}}`}</code>, for example <code className="mono">slot_taken</code> (409) when a booking would overlap.</p>
          </div>
          <pre className="code">{CURL}</pre>
        </div>
      </section>
      <section className="container section" style={{ paddingTop: 0 }}>
        <div className="section-head"><h2>Endpoints</h2></div>
        <div className="tablewrap">
          <table className="t">
            <thead><tr><th>Method</th><th>Path</th><th>What it does</th></tr></thead>
            <tbody>
              {ENDPOINTS.map(([m, p, d]) => (
                <tr key={p + m}><td>{m}</td><td><code className="mono">{p}</code></td><td>{d}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      <section className="container section" id="webhooks" style={{ paddingTop: 0 }}>
        <div className="split" style={{ alignItems: "start" }}>
          <div className="section-head" style={{ margin: 0 }}>
            <h2>Webhooks</h2>
            <p className="muted">Signed with your secret (HMAC-SHA256 over the timestamp and the body), retried three times, sent once per event.</p>
          </div>
          <pre className="code">{WEBHOOK}</pre>
        </div>
      </section>
    </>
  );
}
