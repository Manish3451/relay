// First run: organisation → first agent from a template → voice → a test call. Each step writes through the API,
// so leaving half-way keeps what was done (the org and the agent exist; the rest has sensible defaults).
import { useCallback, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router";

import { accountApi } from "../../api/account";
import { agentsApi, numbersApi } from "../../api/agents";
import type { Agent, AgentTemplate } from "../../api/types";
import { LiveCall } from "../../components/LiveCall";
import { VoicePicker } from "../../components/VoicePicker";
import { Async, FormError, HeadRow, KV, PanelBox, SelectField, TextField } from "../../components/ui";
import { browserTimeZone, TIME_ZONES, titleCase } from "../../lib/format";
import { selectOrg, useOrg } from "../../lib/org";
import { useApi, useMutation } from "../../lib/useApi";

const STEPS = ["Organisation", "First agent", "Voice", "Test call"];

export function Onboarding() {
  const { org, role, refresh } = useOrg();
  const [step, setStep] = useState(org ? 1 : 0);
  const [agent, setAgent] = useState<Agent | null>(null);

  return (
    <>
      <HeadRow title="Set up your workspace" sub="Four steps. You can change everything later." />
      <div className="steps">
        {STEPS.map((s, i) => (
          <span key={s} aria-current={i === step ? "step" : undefined}>
            {i + 1} {s}
          </span>
        ))}
      </div>
      <div className="two">
        {step === 0 ? <OrgStep onDone={async () => { await refresh(); setStep(1); }} /> : null}
        {step === 1 ? <AgentStep onDone={(a) => { setAgent(a); setStep(2); }} /> : null}
        {step === 2 && agent ? <VoiceStep agent={agent} onDone={(a) => { setAgent(a); setStep(3); }} /> : null}
        {step === 3 && agent ? <TestStep agent={agent} /> : null}
        <PanelBox title="Your organisation">
          {org ? (
            <>
              <KV rows={[["Name", org.name], ["Time zone", org.time_zone], ["Your role", role ? titleCase(role) : ""]]} />
              <p className="hint">Every record is kept to this organisation by row level security in Postgres.</p>
            </>
          ) : (
            <p className="small muted">Not created yet. An organisation is one business: its agents, calls, contacts and bookings.</p>
          )}
        </PanelBox>
      </div>
    </>
  );
}

function OrgStep({ onDone }: { onDone: () => Promise<void> }) {
  const [name, setName] = useState("");
  const [tz, setTz] = useState(browserTimeZone());
  const create = useMutation(accountApi.createOrg);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const org = await create.run({ name: name.trim(), time_zone: tz });
    if (org) {
      selectOrg(org.id);
      await onDone();
    }
  };

  return (
    <PanelBox title="Your organisation">
      <form onSubmit={(e) => void submit(e)} style={{ display: "grid", gap: "var(--space-md)" }}>
        <div className="formgrid">
          <TextField label="Business name" value={name} onChange={(e) => setName(e.target.value)} required error={create.error?.fields.name} />
          <SelectField label="Time zone" value={tz} onChange={(e) => setTz(e.target.value)} error={create.error?.fields.time_zone}>
            {TIME_ZONES.map((z) => <option key={z}>{z}</option>)}
          </SelectField>
        </div>
        <p className="hint">Business hours, a first service and a first resource are created with defaults; change them in Calendar.</p>
        <FormError error={create.error} />
        <div><button className="btn btn--ink" type="submit" disabled={create.busy || !name.trim()}>{create.busy ? "Creating…" : "Create organisation"}</button></div>
      </form>
    </PanelBox>
  );
}

function AgentStep({ onDone }: { onDone: (a: Agent) => void }) {
  const { org } = useOrg();
  const templates = useApi(() => agentsApi.templates(), []);
  const [picked, setPicked] = useState<AgentTemplate>("booking");
  const [name, setName] = useState("Front desk");
  const create = useMutation(agentsApi.create);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const tpl = templates.data?.find((t) => t.template === picked);
    const spec = tpl ? { ...tpl.spec, business_name: tpl.spec.business_name || org?.name || "" } : undefined;
    const a = await create.run({ name: name.trim(), template: picked, spec });
    if (a) onDone(a);
  };

  return (
    <PanelBox title="Pick a template">
      <Async state={templates}>
        {(list) => (
          <form onSubmit={(e) => void submit(e)} style={{ display: "grid", gap: "var(--space-md)" }}>
            <div className="tpl" role="radiogroup" aria-label="Template">
              {list.map((t) => (
                <label key={t.template}>
                  <input type="radio" name="tpl" checked={picked === t.template} onChange={() => setPicked(t.template)} /> <b>{t.name}</b>
                  <span className="muted">{t.description}</span>
                </label>
              ))}
            </div>
            <div className="formgrid">
              <TextField label="Agent name" value={name} onChange={(e) => setName(e.target.value)} required error={create.error?.fields.name} />
            </div>
            <FormError error={create.error} />
            <div><button className="btn btn--ink" type="submit" disabled={create.busy || !name.trim()}>{create.busy ? "Creating…" : "Create agent"}</button></div>
          </form>
        )}
      </Async>
    </PanelBox>
  );
}

function VoiceStep({ agent, onDone }: { agent: Agent; onDone: (a: Agent) => void }) {
  const [voice, setVoice] = useState(agent.draft.voice.voice);
  const [speed, setSpeed] = useState(agent.draft.voice.speed);
  const save = useMutation(async () => {
    const updated = await agentsApi.update(agent.id, { draft: { ...agent.draft, voice: { ...agent.draft.voice, voice, speed } } });
    // a free browser line so the agent can be called right away (no phone company involved)
    await numbersApi.create({ provider: "browser", label: `${updated.name} test line`, agent_id: updated.id });
    return updated;
  });

  return (
    <PanelBox title="Voice">
      <div className="formgrid">
        <div className="field" style={{ gridColumn: "1 / -1" }}>
          <span className="lbl">Voice · press ▶ to hear it</span>
          <VoicePicker value={voice} language={agent.draft.voice.language} onChange={setVoice} />
        </div>
        <SelectField label="Speed" value={String(speed)} onChange={(e) => setSpeed(Number(e.target.value))}>
          {[1.0, 1.1, 1.15, 1.25].map((s) => <option key={s} value={s}>{s.toFixed(2)}x</option>)}
        </SelectField>
      </div>
      <p className="hint">Speech runs on the self-hosted speech service by default. Hosted providers switch on in Integrations once a key is set.</p>
      <FormError error={save.error} />
      <div style={{ display: "flex", gap: 8 }}>
        <button type="button" className="btn btn--ink" disabled={save.busy} onClick={async () => { const a = await save.run(); if (a) onDone(a); }}>
          {save.busy ? "Saving…" : "Save and continue"}
        </button>
      </div>
    </PanelBox>
  );
}

function TestStep({ agent }: { agent: Agent }) {
  const navigate = useNavigate();
  const getTicket = useCallback(() => agentsApi.testCall(agent.id, true), [agent.id]);
  return (
    <PanelBox title="Test call">
      <p className="small muted">Call {agent.name} from this browser. Try asking for a time, then change your mind.</p>
      <LiveCall getTicket={getTicket} />
      <div style={{ display: "flex", gap: 8 }}>
        <Link className="btn btn--card" to={`/app/agents/${agent.id}`}>Edit the agent</Link>
        <button type="button" className="btn btn--ink" onClick={() => navigate("/app/agents")}>Finish</button>
      </div>
    </PanelBox>
  );
}
