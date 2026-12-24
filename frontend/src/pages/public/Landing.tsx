import { Link } from "react-router";

import { ExampleSlip } from "./ExampleSlip";

const AGENT_FILE = `{
  "name": "Front desk",
  "voice": { "tts": "speech", "stt": "speech" },
  "flow": ["greet", "identify", "collect", "confirm", "act", "close"],
  "tools": {
    "collect": ["check_availability"],
    "act":     ["book_slot", "send_confirmation"],
    "any":     ["transfer_to_human", "schedule_callback"]
  },
  "after_call": ["update_crm", "webhook", "follow_up_if_missed"]
}`;

export function Landing() {
  return (
    <>
      <section className="corridor">
        <div className="inner">
          <h1>Phone agents that do the work</h1>
          <p className="lead">They answer, book, call back. Every action is checked.</p>
          <div className="actions">
            <Link className="btn btn--ink" to="/signup">Start free</Link>
            <Link to="/features">See how a call moves through Relay</Link>
          </div>
        </div>
      </section>

      <section className="section desk">
        <div className="container pinned">
          <div className="hold">
            <ExampleSlip />
          </div>
          <div className="panels">
            <Panel n="1" title="It hears when you stop">
              A turn model decides you are done. Hearing starts before the pause ends.
            </Panel>
            <Panel n="2" title="It may only do what the step allows">
              The agent follows a flow you write: greet, identify, collect, confirm, act. Each step opens its own set of tools.
            </Panel>
            <Panel n="3" title="The database has the last word">
              Two callers, one slot: the second booking is refused. Retries never book twice.
            </Panel>
            <Panel n="4" title="It follows up on its own">
              A text after the call, a callback at five, a reminder the day before.
            </Panel>
          </div>
        </div>
      </section>

      <section className="section">
        <div className="container">
          <div className="section-head"><h2>What an agent can do</h2></div>
          <div className="rows">
            <Row title="Answer and book">Check, book, move or cancel, on the built-in calendar or yours.</Row>
            <Row title="Call out">Reminders, callbacks and campaigns, in each contact’s time zone.</Row>
            <Row title="Know the caller">Find or create them; update the record after.</Row>
            <Row title="Hand over">To a person when asked, or when a system is down.</Row>
            <Row title="Tell your systems">Webhooks, texts, emails, and a follow-up call when needed.</Row>
          </div>
        </div>
      </section>

      <section className="section" style={{ paddingTop: 0 }}>
        <div className="container split">
          <div className="section-head" style={{ margin: 0 }}>
            <h2>An agent is a readable file</h2>
            <p className="muted">Prompt, flow, tools and voice in one object.</p>
          </div>
          <pre className="code">{AGENT_FILE}</pre>
        </div>
      </section>

      <section className="section" style={{ paddingTop: 0 }}>
        <div className="container">
          <div className="section-head"><h2>Questions</h2></div>
          <div className="rows">
            <details>
              <summary>Which voices and models does it use?</summary>
              <p>By default, self-hosted speech models on a rented GPU that sleeps when idle, and an offline rule-based brain. Deepgram, ElevenLabs, an LLM through OpenRouter and Twilio switch on only when you add a key.</p>
            </details>
            <details>
              <summary>Can it double-book?</summary>
              <p>No. Bookings are checked by a database rule (an exclusion constraint), not by the AI. A retried request with the same key returns the first booking.</p>
            </details>
            <details>
              <summary>Will it call people who said no?</summary>
              <p>No. Before every outbound call, code checks consent, the do-not-call list and calling hours in the contact’s own time zone. A blocked call is recorded with its reason and never dialled.</p>
            </details>
            <details>
              <summary>Does it say it is an AI?</summary>
              <p>Yes. The platform adds a disclosure line to the start of every call. An agent’s prompt cannot remove it.</p>
            </details>
          </div>
        </div>
      </section>

      <section className="board close">
        <div className="container">
          <h2>Build your first agent</h2>
          <Link className="btn btn--card" to="/signup">Start free</Link>
        </div>
      </section>
    </>
  );
}

function Panel({ n, title, children }: { n: string; title: string; children: string }) {
  return (
    <div className="panel">
      <span className="n">{n}</span>
      <h2>{title}</h2>
      <p>{children}</p>
    </div>
  );
}

function Row({ title, children }: { title: string; children: string }) {
  return (
    <div>
      <h3>{title}</h3>
      <p>{children}</p>
    </div>
  );
}
