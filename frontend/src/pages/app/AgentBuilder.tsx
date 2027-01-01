// The agent builder: edit the draft (prompt, flow states and their tools, voice, after-call actions), test it in
// the browser, publish it as a frozen version, or roll back. Calls in progress keep the version they started on.
import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router";

import { agentsApi } from "../../api/agents";
import { calendarApi } from "../../api/crm";
import { integrationsApi } from "../../api/platform";
import {
  STATE_NAMES, type Agent, type AgentSpec, type FlowState, type Integration, type StateName, type ToolInfo, type ToolName,
} from "../../api/types";
import { Dialog, useConfirm, useToast } from "../../components/feedback";
import { AgentStatusTag } from "../../components/status";
import {
  Async, FormError, HeadRow, Loading, PanelBox, SelectField, Switch, TextField, ErrorState,
} from "../../components/ui";
import { ExtractionEditor, fieldErrors } from "../../components/ExtractionEditor";
import { PromptEditor } from "../../components/PromptEditor";
import { VoicePicker } from "../../components/VoicePicker";
import { useCrumb } from "../../lib/crumb";
import { fmtWhen, titleCase } from "../../lib/format";
import { useOrg } from "../../lib/org";
import { useApi, useMutation } from "../../lib/useApi";

type Tab = "flow" | "tools" | "voice" | "after" | "versions";
const TABS: [Tab, string][] = [["flow", "Prompt and flow"], ["tools", "Tools"], ["voice", "Voice"], ["after", "After the call"], ["versions", "Versions"]];

export function AgentBuilder() {
  const { id = "" } = useParams();
  const agent = useApi(() => agentsApi.get(id), [id]);
  const tools = useApi(() => agentsApi.tools(), []);
  const integrations = useApi(() => integrationsApi.list(), []);
  useCrumb(agent.data?.name);

  if (agent.error && !agent.data) return <ErrorState error={agent.error} retry={() => void agent.refetch()} />;
  if (!agent.data) return <Loading />;
  return (
    <Editor
      key={agent.data.id}
      agent={agent.data}
      tools={tools.data ?? []}
      integrations={integrations.data ?? []}
      onSaved={(a) => agent.setData(a)}
      reload={agent.refetch}
    />
  );
}

function Editor({ agent, tools, integrations, onSaved, reload }: {
  agent: Agent;
  tools: ToolInfo[];
  integrations: Integration[];
  onSaved: (a: Agent) => void;
  reload: () => Promise<void>;
}) {
  const { can } = useOrg();
  const toast = useToast();
  const confirm = useConfirm();
  const navigate = useNavigate();
  const location = useLocation();
  const [tab, setTab] = useState<Tab>("flow");
  const [spec, setSpec] = useState<AgentSpec>(agent.draft);
  const [name, setName] = useState(agent.name);
  const [publishing, setPublishing] = useState(false);
  const [published, setPublished] = useState<number | null>(null); // the version just published: shows "what now?"
  const dirty = useMemo(() => name !== agent.name || JSON.stringify(spec) !== JSON.stringify(agent.draft), [spec, name, agent]);
  const editable = can("member");

  // a save, publish or rollback returns a new agent: the form follows it (the tab you are on stays)
  useEffect(() => {
    setSpec(agent.draft);
    setName(agent.name);
  }, [agent.updated_at, agent.draft, agent.name]);

  useEffect(() => {
    if (location.hash === "#test") navigate(`/app/agents/${agent.id}/call`, { replace: true });
  }, [location.hash, agent.id, navigate]);

  useEffect(() => {
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  const save = useMutation(() => agentsApi.update(agent.id, { name, draft: spec }));
  const setStatus = useMutation((status: "live" | "paused") => agentsApi.update(agent.id, { status }));

  const doSave = async () => {
    if (spec.extraction && Object.keys(fieldErrors(spec.extraction)).length) {
      setTab("after");
      toast("Fix the capture fields first (marked in red)", "bad");
      return undefined;
    }
    const a = await save.run();
    if (a) {
      onSaved(a);
      toast("Draft saved");
    }
    return a;
  };

  const remove = async () => {
    if (!(await confirm({ title: `Delete ${agent.name}?`, body: "Its calls stay in the call log. This cannot be undone.", confirmLabel: "Delete agent", danger: true }))) return;
    try {
      await agentsApi.remove(agent.id);
      navigate("/app/agents");
    } catch (e) {
      toast(e instanceof Error ? e.message : "Could not delete", "bad");
    }
  };

  const patch = (p: Partial<AgentSpec>) => setSpec((s) => ({ ...s, ...p }));

  // ⌘S / Ctrl+S saves the draft from anywhere in the builder, as in any editor
  const saveKey = useRef<() => void>(() => undefined);
  useEffect(() => {
    saveKey.current = () => {
      if (dirty && editable && !save.busy) void doSave();
    };
  });
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "s") {
        e.preventDefault();
        saveKey.current();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  const configured = (kind: Integration["kind"]) => integrations.find((i) => i.kind === kind)?.configured ?? false;
  const nextVersion = (agent.published_version ?? 0) + 1;
  // the test call has its own full-screen page; unsaved changes are saved first so the call hears them
  const openTestCall = async (version: "draft" | "live" = "draft") => {
    if (dirty && editable && !(await doSave())) return;
    markTested(agent.id);
    navigate(`/app/agents/${agent.id}/call${version === "live" ? "?version=live" : ""}`);
  };

  return (
    <>
      <HeadRow
        title={<>{agent.name} <AgentStatusTag status={agent.status} /></>}
        sub={
          agent.published_version
            ? `Live version v${agent.published_version}.${agent.draft_changed || dirty ? " The draft has changes that are not published." : " The draft matches it."}`
            : "Not published yet. Test calls use the draft."
        }
        actions={
          editable ? (
            <>
              {agent.status === "live" ? (
                <button type="button" className="btn btn--card" disabled={setStatus.busy} onClick={async () => { const a = await setStatus.run("paused"); if (a) onSaved(a); }}>Pause</button>
              ) : agent.published_version ? (
                <button type="button" className="btn btn--card" disabled={setStatus.busy} onClick={async () => { const a = await setStatus.run("live"); if (a) onSaved(a); }}>Go live</button>
              ) : null}
              <button type="button" className="btn btn--card" disabled={!dirty || save.busy} onClick={() => void doSave()}>
                {save.busy ? "Saving…" : dirty ? "Save draft" : "Saved"}
              </button>
              <button type="button" className="btn btn--ink" onClick={() => setPublishing(true)}>Publish v{nextVersion}</button>
            </>
          ) : null
        }
      />
      <FormError error={save.error ?? setStatus.error} />
      {save.error?.fields && Object.keys(save.error.fields).length ? (
        <ul className="err">{Object.entries(save.error.fields).map(([k, v]) => <li key={k}>{k}: {v}</li>)}</ul>
      ) : null}

      <SetupGuide agent={agent} spec={spec} dirty={dirty} editable={editable} onSave={() => void doSave()} saving={save.busy}
        onTest={() => void openTestCall()} onPublish={() => setPublishing(true)} />

      <nav className="tabs" aria-label="Agent sections">
        {TABS.map(([t, label]) => (
          <a key={t} href={`#${t}`} aria-current={tab === t ? "page" : undefined} onClick={(e) => { e.preventDefault(); setTab(t); }}>{label}</a>
        ))}
        <Link to="/app/knowledge">Knowledge</Link>
        <Link to={`/app/calls?agent_id=${agent.id}`}>Calls</Link>
      </nav>

      <div className="two">
        <div style={{ display: "grid", gap: "var(--space-lg)" }}>
          {tab === "flow" ? (
            <>
              <PanelBox title="Prompt">
                <TextField label="Agent name" value={name} onChange={(e) => setName(e.target.value)} disabled={!editable} />
                <PromptEditor value={spec.prompt} template={agent.template} onChange={(prompt) => patch({ prompt })} disabled={!editable}
                  error={save.error?.fields["draft.prompt"]} llmOn={spec.brain.provider === "openrouter" && configured("openrouter")} />
                <TextField label="Greeting (said after the disclosure line)" value={spec.greeting} onChange={(e) => patch({ greeting: e.target.value })} disabled={!editable} />
                <div className="formgrid">
                  <TextField label="Agent's name (what it calls itself)" placeholder="Ava" value={spec.persona_name ?? ""} onChange={(e) => patch({ persona_name: e.target.value })} disabled={!editable} maxLength={40} hint="Empty: it just says “an automated assistant”." error={save.error?.fields["draft.persona_name"]} />
                  <TextField label="Business name (in the disclosure)" value={spec.business_name} onChange={(e) => patch({ business_name: e.target.value })} disabled={!editable} />
                  <ServiceSelect value={spec.default_service} onChange={(v) => patch({ default_service: v })} disabled={!editable} />
                  <TextField label="Transfer to (phone)" placeholder="+15550104499" value={spec.transfer_number ?? ""} onChange={(e) => patch({ transfer_number: e.target.value || null })} disabled={!editable} hint="Empty: the agent takes a message instead." error={save.error?.fields["draft.transfer_number"]} />
                  <SelectField label="Transfer after failed tries" value={String(spec.max_failed_tries)} onChange={(e) => patch({ max_failed_tries: Number(e.target.value) })} disabled={!editable}>
                    {[1, 2, 3, 4, 5].map((n) => <option key={n}>{n}</option>)}
                  </SelectField>
                </div>
                <p className="hint">Disclosure said first on every call: “{disclosure(spec)}”</p>
              </PanelBox>
              <FlowEditor spec={spec} setSpec={setSpec} tools={tools} editable={editable} />
            </>
          ) : null}
          {tab === "tools" ? <ToolsPanel spec={spec} setSpec={setSpec} tools={tools} editable={editable} /> : null}
          {tab === "voice" ? <VoicePanel spec={spec} patch={patch} configured={configured} editable={editable} /> : null}
          {tab === "after" ? (
            <>
              <AfterPanel spec={spec} patch={patch} editable={editable} />
              <ExtractionEditor value={spec.extraction} onChange={(extraction) => patch({ extraction })} editable={editable} />
            </>
          ) : null}
          {tab === "versions" ? <Versions agent={agent} onRolledBack={(a) => { onSaved(a); void reload(); }} /> : null}
        </div>
        <div style={{ display: "grid", gap: "var(--space-lg)" }}>
          <PanelBox title="Test call" id="test">
            <p className="small muted">Opens a full-screen call with the {dirty ? "draft (your changes are saved first)" : "current draft"}. It starts talking right away. Free: your browser is the phone.</p>
            <div><button type="button" className="btn btn--ink" onClick={() => void openTestCall()}>Start test call</button></div>
          </PanelBox>
          <PanelBox title="Allowed tools by state">
            <div className="toollist">
              {spec.flow.states.map((s) => (
                <div key={s.name}>
                  <b className="small">{titleCase(s.name)}</b>
                  <span className="muted small">{[...s.tools, ...spec.flow.any_tools].join(", ") || "no tools"}</span>
                  <span />
                </div>
              ))}
            </div>
            <p className="hint">The orchestrator refuses any tool not listed for the state the call is in.</p>
          </PanelBox>
          {editable ? (
            <div><button type="button" className="btn btn--danger btn--sm" onClick={() => void remove()}>Delete agent</button></div>
          ) : null}
        </div>
      </div>

      {publishing ? (
        <PublishDialog
          agent={agent}
          dirty={dirty}
          version={nextVersion}
          saveFirst={doSave}
          onClose={() => setPublishing(false)}
          onPublished={async () => {
            setPublishing(false);
            setPublished(nextVersion);
            await reload();
          }}
        />
      ) : null}

      {published ? (
        <PublishedDialog
          agent={agent}
          version={published}
          busy={setStatus.busy}
          onClose={() => setPublished(null)}
          onTest={() => { setPublished(null); void openTestCall("live"); }}
          onGoLive={async () => {
            const a = await setStatus.run("live");
            if (a) {
              onSaved(a);
              setPublished(null);
              toast(`${agent.name} is live`);
            }
          }}
        />
      ) : null}
    </>
  );
}

const TESTED_KEY = (id: string) => `relay:tested:${id}`;
function markTested(id: string) {
  try { localStorage.setItem(TESTED_KEY(id), "1"); } catch { /* private mode: the guide just won't tick step 2 */ }
}
function wasTested(id: string): boolean {
  try { return localStorage.getItem(TESTED_KEY(id)) === "1"; } catch { return false; }
}

// 1 set up → 2 test call → 3 publish. Each step says what to do; the first one not done is highlighted.
function SetupGuide({ agent, spec, dirty, editable, saving, onSave, onTest, onPublish }: {
  agent: Agent; spec: AgentSpec; dirty: boolean; editable: boolean; saving: boolean;
  onSave: () => void; onTest: () => void; onPublish: () => void;
}) {
  const setUp = !dirty && Boolean(spec.business_name.trim() && spec.greeting.trim());
  const tested = wasTested(agent.id) || Boolean(agent.published_version);
  const isPublished = Boolean(agent.published_version) && !agent.draft_changed && !dirty;
  const done = [setUp, tested, isPublished];
  const now = done.indexOf(false);
  const state = (i: number) => (done[i] ? "done" : i === now ? "now" : "todo");
  return (
    <ol className="guide" aria-label="Set up this agent" style={{ listStyle: "none", padding: 0 }}>
      <li className="guide-step" data-state={state(0)}>
        <span className="n">{done[0] ? "✓" : 1}</span>
        <b>Set it up</b>
        <p>Business name, greeting and how it talks, below. Then save.</p>
        {editable && dirty ? <button type="button" className="btn btn--card btn--sm" disabled={saving} onClick={onSave}>{saving ? "Saving…" : "Save draft"}</button> : null}
      </li>
      <li className="guide-step" data-state={state(1)}>
        <span className="n">{done[1] ? "✓" : 2}</span>
        <b>Test call</b>
        <p>Talk to it in your browser, full screen. Free, no phone needed.</p>
        <button type="button" className={`btn btn--sm ${now === 1 ? "btn--ink" : "btn--card"}`} onClick={onTest}>Start test call</button>
      </li>
      <li className="guide-step" data-state={state(2)}>
        <span className="n">{done[2] ? "✓" : 3}</span>
        <b>Publish</b>
        <p>{isPublished ? `v${agent.published_version} is published.` : "Freeze this draft as a version that takes real calls."}</p>
        {editable && !isPublished ? <button type="button" className={`btn btn--sm ${now === 2 ? "btn--ink" : "btn--card"}`} onClick={onPublish}>Publish</button> : null}
      </li>
    </ol>
  );
}

function PublishedDialog({ agent, version, busy, onClose, onTest, onGoLive }: {
  agent: Agent; version: number; busy: boolean; onClose: () => void; onTest: () => void; onGoLive: () => void;
}) {
  const live = agent.status === "live";
  return (
    <Dialog title={`v${version} is published`} onClose={onClose}>
      <p className="small">New calls to {agent.name} now use v{version}. What next?</p>
      <div className="published">
        <div className="choice">
          <div><b>Test it in the browser</b><p>A free full-screen call with v{version}.</p></div>
          <button type="button" className="btn btn--ink" onClick={onTest}>Test call</button>
        </div>
        <div className="choice">
          <div>
            <b>{live ? "It is already live" : "Run it"}</b>
            <p>
              {live ? `It answers calls on its phone numbers with v${version}.` : "Switch it on: it starts answering calls on its phone numbers."}
            </p>
          </div>
          {live ? (
            <Link className="btn btn--card" to="/app/live">Live calls</Link>
          ) : (
            <button type="button" className="btn btn--card" disabled={busy} onClick={onGoLive}>{busy ? "Starting…" : "Go live"}</button>
          )}
        </div>
        <p className="hint">No phone number yet? <Link to="/app/numbers">Add one</Link>: a free browser line, or Twilio once it is set up.</p>
      </div>
      <div className="dialog-acts">
        <button type="button" className="btn btn--card" onClick={onClose}>Later</button>
      </div>
    </Dialog>
  );
}

function disclosure(spec: AgentSpec): string {
  const name = (spec.persona_name ?? "").trim();
  const me = name ? `${name}, an automated assistant` : "an automated assistant";
  return `Hi, this is ${me} for ${spec.business_name || "this business"}. This call may be recorded.`;
}

function ServiceSelect({ value, onChange, disabled }: { value: string | null; onChange: (v: string | null) => void; disabled: boolean }) {
  const services = useApi(() => calendarApi.services(), []);
  return (
    <SelectField label="Default service" value={value ?? ""} onChange={(e) => onChange(e.target.value || null)} disabled={disabled} hint="Empty: the agent asks which service.">
      <option value="">Ask the caller</option>
      {(services.data ?? []).filter((s) => s.active).map((s) => <option key={s.id} value={s.name}>{s.name}</option>)}
    </SelectField>
  );
}

function FlowEditor({ spec, setSpec, tools, editable }: {
  spec: AgentSpec;
  setSpec: (f: (s: AgentSpec) => AgentSpec) => void;
  tools: ToolInfo[];
  editable: boolean;
}) {
  const states = spec.flow.states;
  const setStates = (next: FlowState[]) => setSpec((s) => ({ ...s, flow: { ...s.flow, states: next } }));
  const update = (i: number, p: Partial<FlowState>) => setStates(states.map((st, j) => (j === i ? { ...st, ...p } : st)));
  const move = (i: number, d: -1 | 1) => {
    const j = i + d;
    if (j < 1 || j >= states.length) return; // greet stays first
    const next = [...states];
    [next[i], next[j]] = [next[j] as FlowState, next[i] as FlowState];
    setStates(next);
  };
  const unused = STATE_NAMES.filter((n) => !states.some((s) => s.name === n));
  const [adding, setAdding] = useState<StateName | "">("");
  const toolNames = tools.map((t) => t.name);

  return (
    <PanelBox title="Flow states" right={<span className="hint">The model can only use the tools of the state it is in</span>}>
      <div className="flow">
        {states.map((st, i) => (
          <div className="st" key={st.name}>
            <span className="i">{i + 1}</span>
            <div>
              <b>{titleCase(st.name)}</b>
              <label className="visually-hidden" htmlFor={`ins-${st.name}`}>Instruction for {st.name}</label>
              <textarea id={`ins-${st.name}`} className="input" value={st.instruction} disabled={!editable} onChange={(e) => update(i, { instruction: e.target.value })} />
              <div className="toolpick" aria-label={`Tools in ${st.name}`}>
                {toolNames.map((t) => {
                  const on = st.tools.includes(t);
                  return (
                    <button key={t} type="button" className="tag mono" aria-pressed={on} disabled={!editable}
                      onClick={() => update(i, { tools: on ? st.tools.filter((x) => x !== t) : [...st.tools, t] })}>
                      {t}
                    </button>
                  );
                })}
              </div>
            </div>
            {editable && i > 0 ? (
              <div style={{ display: "grid", gap: 4 }}>
                <button type="button" className="btn btn--card btn--sm" onClick={() => move(i, -1)} disabled={i === 1} aria-label={`Move ${st.name} up`}>Up</button>
                <button type="button" className="btn btn--card btn--sm" onClick={() => move(i, 1)} disabled={i === states.length - 1} aria-label={`Move ${st.name} down`}>Down</button>
                <button type="button" className="btn btn--danger btn--sm" onClick={() => setStates(states.filter((_, j) => j !== i))}>Remove</button>
              </div>
            ) : <span />}
          </div>
        ))}
        {editable && unused.length ? (
          <div style={{ display: "flex", gap: 8, alignItems: "end" }}>
            <SelectField label="Add a state" value={adding} onChange={(e) => setAdding(e.target.value as StateName | "")}>
              <option value="">Choose…</option>
              {unused.map((n) => <option key={n} value={n}>{titleCase(n)}</option>)}
            </SelectField>
            <button type="button" className="btn btn--card btn--sm" disabled={!adding}
              onClick={() => { if (adding) { setStates([...states, { name: adding, instruction: "", tools: [] }]); setAdding(""); } }}>
              Add state
            </button>
          </div>
        ) : null}
      </div>
    </PanelBox>
  );
}

function ToolsPanel({ spec, setSpec, tools, editable }: {
  spec: AgentSpec;
  setSpec: (f: (s: AgentSpec) => AgentSpec) => void;
  tools: ToolInfo[];
  editable: boolean;
}) {
  const any = spec.flow.any_tools;
  const toggle = (t: ToolName, on: boolean) =>
    setSpec((s) => ({ ...s, flow: { ...s.flow, any_tools: on ? [...any, t] : any.filter((x) => x !== t) } }));
  const usedIn = (t: ToolName) => spec.flow.states.filter((s) => s.tools.includes(t)).map((s) => s.name);
  if (!tools.length) return <Loading />;
  return (
    <PanelBox title="Tools">
      <p className="small muted">Switch on to allow a tool in every state. Per-state tools are set on each flow state.</p>
      <div className="toollist">
        {tools.map((t) => (
          <div key={t.name}>
            <code>{t.name}</code>
            <span className="muted small">
              {t.description}. <i>Checked by code:</i> {t.checked_by}
              {usedIn(t.name).length ? ` In: ${usedIn(t.name).join(", ")}.` : ""}
            </span>
            <Switch checked={any.includes(t.name)} onChange={(on) => toggle(t.name, on)} label={`${t.name} in every state`} disabled={!editable} />
          </div>
        ))}
      </div>
    </PanelBox>
  );
}

// Switching to Hindi: Kokoro voices speak English only, so take the Maya 2 voice of the same gender.
function voiceFor(language: string, voice: string): string {
  if (language !== "hi" || voice === "Nivedita" || voice === "Abhay") return voice;
  return /^.m_|calm-male/.test(voice) ? "Abhay" : "Nivedita";
}

function VoicePanel({ spec, patch, configured, editable }: {
  spec: AgentSpec;
  patch: (p: Partial<AgentSpec>) => void;
  configured: (k: Integration["kind"]) => boolean;
  editable: boolean;
}) {
  const v = spec.voice;
  const setVoice = (p: Partial<AgentSpec["voice"]>) => patch({ voice: { ...v, ...p } });
  const b = spec.brain;
  return (
    <PanelBox title="Voice and providers">
      <div className="formgrid" id="voice">
        <div className="field" style={{ gridColumn: "1 / -1" }}>
          <span className="lbl">Voice · press ▶ to hear it</span>
          <VoicePicker value={v.voice} language={v.language} onChange={(id) => setVoice({ voice: id })} disabled={!editable} />
        </div>
        <SelectField label="Speed" value={String(v.speed)} onChange={(e) => setVoice({ speed: Number(e.target.value) })} disabled={!editable}>
          {[0.9, 1.0, 1.1, 1.15, 1.25, 1.4].map((s) => <option key={s} value={s}>{s.toFixed(2)}x</option>)}
        </SelectField>
        <SelectField label="Speech to text" value={v.stt} onChange={(e) => setVoice({ stt: e.target.value as AgentSpec["voice"]["stt"] })} disabled={!editable}>
          <option value="speech">Self-hosted speech service</option>
          <option value="deepgram" disabled={!configured("deepgram")}>Deepgram{configured("deepgram") ? "" : " (add a key)"}</option>
          <option value="fake">Fake (tests only)</option>
        </SelectField>
        <SelectField label="Text to speech" value={v.tts} onChange={(e) => setVoice({ tts: e.target.value as AgentSpec["voice"]["tts"] })} disabled={!editable}>
          <option value="speech">Self-hosted speech service</option>
          <option value="elevenlabs" disabled={!configured("elevenlabs")}>ElevenLabs{configured("elevenlabs") ? "" : " (add a key)"}</option>
          <option value="fake">Fake (silence, tests only)</option>
        </SelectField>
        <SelectField label="Brain" value={b.provider} onChange={(e) => patch({ brain: { ...b, provider: e.target.value as AgentSpec["brain"]["provider"] } })} disabled={!editable}>
          <option value="rules">Offline rule brain (free)</option>
          <option value="openrouter" disabled={!configured("openrouter")}>OpenRouter LLM{configured("openrouter") ? "" : " (add a key)"}</option>
        </SelectField>
        {b.provider === "openrouter" ? (
          <TextField label="Model" value={b.model} onChange={(e) => patch({ brain: { ...b, model: e.target.value } })} disabled={!editable} />
        ) : null}
        <SelectField label="Language" value={v.language} onChange={(e) => setVoice({ language: e.target.value as "en" | "hi", voice: voiceFor(e.target.value, v.voice) })} disabled={!editable}>
          <option value="en">English</option>
          <option value="hi">Hindi</option>
        </SelectField>
        <SelectField label="Silence before replying" value={v.endpointing} onChange={(e) => setVoice({ endpointing: e.target.value as "smart" | "fixed" })} disabled={!editable}>
          <option value="smart">Smart (turn model)</option>
          <option value="fixed">Fixed</option>
        </SelectField>
        {v.endpointing === "fixed" ? (
          <TextField label="Fixed silence (ms)" type="number" min={200} max={2000} step={50} value={v.fixed_silence_ms} onChange={(e) => setVoice({ fixed_silence_ms: Number(e.target.value) })} disabled={!editable} />
        ) : null}
      </div>
      <p className="hint">Paid providers are greyed out until their key is set on the server (see Integrations).</p>
    </PanelBox>
  );
}

function AfterPanel({ spec, patch, editable }: { spec: AgentSpec; patch: (p: Partial<AgentSpec>) => void; editable: boolean }) {
  const a = spec.after_call;
  const set = (p: Partial<AgentSpec["after_call"]>) => patch({ after_call: { ...a, ...p } });
  const rows: [keyof AgentSpec["after_call"], string, string][] = [
    ["send_confirmation", "send_confirmation", "a text or email after a booking (logged, not sent, until a provider key is set)"],
    ["update_crm", "update_crm", "write the outcome and notes to the contact"],
    ["webhook", "send_webhook", "post call.ended, call.extracted and booking events to your URLs (Settings, Webhooks)"],
    ["follow_up_if_missed", "follow_up_if_missed", "schedule another call when the goal was not reached"],
  ];
  return (
    <PanelBox title="After the call">
      <div className="toollist">
        {rows.map(([k, code, desc]) => (
          <div key={k}>
            <code>{code}</code>
            <span className="muted small">{desc}</span>
            <Switch checked={Boolean(a[k])} onChange={(on) => set({ [k]: on })} label={code} disabled={!editable} />
          </div>
        ))}
      </div>
      <div className="formgrid">
        <SelectField label="Confirmation by" value={a.confirmation_channel} onChange={(e) => set({ confirmation_channel: e.target.value as "sms" | "email" })} disabled={!editable}>
          <option value="sms">SMS</option>
          <option value="email">Email</option>
        </SelectField>
        <TextField label="Follow up after (hours)" type="number" min={1} max={336} value={a.follow_up_delay_hours} onChange={(e) => set({ follow_up_delay_hours: Number(e.target.value) })} disabled={!editable || !a.follow_up_if_missed} />
      </div>
    </PanelBox>
  );
}

function Versions({ agent, onRolledBack }: { agent: Agent; onRolledBack: (a: Agent) => void }) {
  const versions = useApi(() => agentsApi.versions(agent.id), [agent.id, agent.published_version]);
  const confirm = useConfirm();
  const toast = useToast();
  const { can } = useOrg();
  const rollback = async (v: number) => {
    if (!(await confirm({ title: `Load v${v} into the draft?`, body: "The current draft is replaced. Publish afterwards to make it live.", confirmLabel: `Load v${v}` }))) return;
    try {
      onRolledBack(await agentsApi.rollback(agent.id, v));
      toast(`Draft is now v${v}`);
    } catch (e) {
      toast(e instanceof Error ? e.message : "Could not roll back", "bad");
    }
  };
  return (
    <PanelBox title="Versions" id="versions" bodyless>
      <Async state={versions} empty={(l) => (l.length ? null : <div className="body"><p className="small muted">Nothing published yet.</p></div>)}>
        {(list) => (
          <div className="tablewrap">
            <table className="t">
              <thead><tr><th>Version</th><th>Note</th><th>Published</th><th /></tr></thead>
              <tbody>
                {list.map((v) => (
                  <tr key={v.id}>
                    <td>v{v.version}{v.version === agent.published_version ? <span className="sub">live</span> : null}</td>
                    <td>{v.note || <span className="muted">no note</span>}</td>
                    <td>{fmtWhen(v.created_at)}</td>
                    <td className="rowacts">{can("member") ? <button type="button" className="btn btn--card btn--sm" onClick={() => void rollback(v.version)}>Load into draft</button> : null}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Async>
    </PanelBox>
  );
}

function PublishDialog({ agent, dirty, version, saveFirst, onClose, onPublished }: {
  agent: Agent;
  dirty: boolean;
  version: number;
  saveFirst: () => Promise<Agent | undefined>;
  onClose: () => void;
  onPublished: () => Promise<void>;
}) {
  const [note, setNote] = useState("");
  const publish = useMutation(async () => {
    if (dirty && !(await saveFirst())) throw new Error("Save the draft first: it has errors.");
    return agentsApi.publish(agent.id, note);
  });
  return (
    <Dialog title={`Publish v${version}`} onClose={onClose}>
      <p className="small">New calls to {agent.name} will use v{version}. Calls already in progress keep their version.</p>
      {dirty ? <div className="notice notice--warn">Your unsaved changes are saved first.</div> : null}
      <TextField label="What changed (optional)" value={note} onChange={(e) => setNote(e.target.value)} maxLength={240} />
      <FormError error={publish.error} />
      <div className="dialog-acts">
        <button type="button" className="btn btn--card" onClick={onClose}>Cancel</button>
        <button type="button" className="btn btn--ink" disabled={publish.busy} onClick={async () => { if (await publish.run()) await onPublished(); }}>
          {publish.busy ? "Publishing…" : `Publish v${version}`}
        </button>
      </div>
    </Dialog>
  );
}
