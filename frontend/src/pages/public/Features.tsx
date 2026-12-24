const PARTS: [string, string][] = [
  ["Phone line", "Twilio or a browser call become one audio stream. The rest never knows which."],
  ["Turn taking", "Voice detection, a turn model and barge-in: talk over the agent and it stops."],
  ["Hearing", "Speech to text with live partial words. Self-hosted by default."],
  ["The flow", "A state machine you edit. Each state lists the tools it may use."],
  ["Tools", "Calendar, CRM, transfer, callbacks, messages, webhooks. Every run logged."],
  ["Speaking", "Sentence by sentence, cancelled the instant the caller talks."],
  ["Scheduler", "One-off, recurring and campaign calls, retries, callbacks, quiet hours."],
  ["Records", "Calls, turns, tool runs, bookings and contacts in Postgres, one org per business."],
  ["Dashboard", "Build, watch live, read traces, run the scenario suite."],
];

const BUDGET: [string, number, number, string, string][] = [
  ["silence window", 0, 30, "vad", "350 ms"],
  ["hearing (starts early)", 18, 14, "stt", "150 ms"],
  ["thinking, first sentence", 32, 26, "llm", "300 ms"],
  ["speaking, first audio", 58, 13, "tts", "150 ms"],
];

export function Features() {
  return (
    <>
      <section className="container page-head">
        <h1>How a call moves through Relay</h1>
        <p className="lead muted">Nine parts. The model proposes; code and the database decide.</p>
      </section>
      <section className="container section" style={{ paddingTop: 0 }}>
        <div className="cards3">
          {PARTS.map(([t, d]) => (
            <div className="stock" key={t}>
              <h2>{t}</h2>
              <p className="small">{d}</p>
            </div>
          ))}
        </div>
      </section>
      <section className="section desk">
        <div className="container split">
          <div className="section-head" style={{ margin: 0 }}>
            <h2>Where the second goes</h2>
            <p className="muted">The budget for one turn, from the caller’s last word to the agent’s first sound. A target, not a measurement: measured times for every real turn are on each call’s detail page.</p>
          </div>
          <div className="stock slip">
            <div className="waterfall">
              {BUDGET.map(([label, left, width, stage, ms]) => (
                <div className="row" key={label}>
                  <span>{label}</span>
                  <div className="lane"><span style={{ left: `${left}%`, width: `${width}%`, background: `var(--stage-${stage})` }} /></div>
                  <span className="fig">{ms}</span>
                </div>
              ))}
              <div className="row">
                <b>target, 95% of turns</b>
                <div className="lane"><span style={{ left: 0, width: "100%", background: "transparent", borderRight: "2px solid var(--color-ink)" }} /></div>
                <b className="fig">1.2 s</b>
              </div>
            </div>
          </div>
        </div>
      </section>
      <section className="container section">
        <div className="section-head"><h2>Swap any provider</h2></div>
        <div className="tablewrap">
          <table className="t">
            <thead><tr><th>Part</th><th>Default (free)</th><th>With your key</th><th>For tests</th></tr></thead>
            <tbody>
              <tr><td>Hearing</td><td>self-hosted speech service on a GPU</td><td>Deepgram</td><td>fake</td></tr>
              <tr><td>Speaking</td><td>self-hosted speech service on a GPU</td><td>ElevenLabs</td><td>fake (silence)</td></tr>
              <tr><td>Thinking</td><td>offline rule brain</td><td>any OpenRouter model</td><td>rule brain</td></tr>
              <tr><td>Phone line</td><td>browser call</td><td>Twilio</td><td>browser only</td></tr>
              <tr><td>Calendar</td><td>built-in</td><td>Google Calendar, Cal.com</td><td>built-in</td></tr>
              <tr><td>Messages</td><td>logged, not sent</td><td>Twilio SMS, Resend email</td><td>logged, not sent</td></tr>
            </tbody>
          </table>
        </div>
      </section>
    </>
  );
}
