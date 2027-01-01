// The full-screen test call: open it and the agent starts talking. No sidebar, no form: an orb that shows who is
// talking, the last words as captions, and three buttons (mute, type, hang up).
//
//   open page ─► wake the voice (useSpeechReady) ─► start the call ─► orb: speaking / listening / thinking
//                                                                    └► ended: outcome + "call again" / details
//
// The browser asks for the microphone once per site (no page can skip that); after "Allow" every call starts
// at once. Denied mic = the call still runs, and you type.
// Sound may only start after a click on the page. Coming from the builder's button counts (same page, same
// click); opening this link fresh (reload, pasted URL) shows "Tap to talk" instead of starting by itself.
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useParams, useSearchParams } from "react-router";

import { agentsApi } from "../../api/agents";
import { callsApi } from "../../api/calls";
import { ExtractionCard } from "../../components/ExtractionCard";
import { outcomeLabel } from "../../components/status";
import { useApi } from "../../lib/useApi";
import { useCallSession } from "../../lib/useCallSession";
import { useSpeechReady } from "../../lib/useSpeechReady";

type Mode = "waking" | "ready" | "connecting" | "speaking" | "listening" | "thinking" | "your-turn" | "ended" | "error";

const LABEL: Record<Mode, string> = {
  waking: "Waking the voice…",
  ready: "Tap to talk",
  connecting: "Connecting…",
  speaking: "Speaking",
  listening: "Listening",
  thinking: "Thinking",
  "your-turn": "Your turn",
  ended: "Call ended",
  error: "Something went wrong",
};

type Captured = { data: Record<string, unknown> | null; error: string | null; number: number };

// After the call the server fills the JSON in a few seconds (postcall/extract.py). Ask every 2 s, give up after 40 s.
function useCaptured(callId: string | null, wanted: boolean): Captured | null {
  const [got, setGot] = useState<Captured | null>(null);
  useEffect(() => {
    setGot(null);
    if (!callId || !wanted) return;
    let alive = true;
    let tries = 0;
    const tick = async () => {
      tries += 1;
      try {
        const c = await callsApi.get(callId);
        const run = c.tool_runs.find((r) => r.tool === "postcall.extract");
        if (!alive) return;
        if (c.extraction || run) {
          setGot({ data: c.extraction, error: run && !run.ok ? run.error : null, number: c.number });
          return;
        }
        setGot({ data: null, error: null, number: c.number });
      } catch {
        if (!alive) return; // the call may not be saved yet: try again
      }
      if (tries < 20) timer = window.setTimeout(() => void tick(), 2000);
      else setGot((g) => ({ data: null, error: "nothing came back in 40 s. Open the call details to check again", number: g?.number ?? 0 }));
    };
    let timer = window.setTimeout(() => void tick(), 1500);
    return () => {
      alive = false;
      window.clearTimeout(timer);
    };
  }, [callId, wanted]);
  return got;
}

function hasClicked(): boolean {
  const ua = (navigator as Navigator & { userActivation?: { hasBeenActive: boolean } }).userActivation;
  return ua ? ua.hasBeenActive : false;
}

export function TestCall() {
  const { id = "" } = useParams();
  const [params] = useSearchParams();
  const useDraft = params.get("version") !== "live";
  const agent = useApi(() => agentsApi.get(id), [id]);
  const { state: voice, ensure } = useSpeechReady();
  const { view, start, sendText, hangup, setMuted } = useCallSession();
  const [typing, setTyping] = useState(false);
  const [text, setText] = useState("");
  const started = useRef(false);

  const getTicket = useCallback(() => agentsApi.testCall(id, useDraft), [id, useDraft]);
  const begin = useCallback(async () => {
    started.current = true;
    await ensure(); // the GPU may have fallen asleep since the page opened ("Call again" after a break)
    void start(getTicket);
  }, [ensure, start, getTicket]);

  const voiceWaiting = voice === "checking" || voice === "waking";
  useEffect(() => {
    if (!voiceWaiting && !started.current && hasClicked()) void begin();
  }, [voiceWaiting, begin]);

  useEffect(() => {
    document.title = `Test call · ${agent.data?.name ?? "Relay"}`;
  }, [agent.data?.name]);

  const liveNo = agent.data?.published_version ?? null;
  const live = useApi(() => (!useDraft && liveNo ? agentsApi.version(id, liveNo) : Promise.resolve(null)), [id, useDraft, liveNo]);
  const spec = useDraft ? agent.data?.draft : live.data?.spec;
  const wantsCapture = Boolean(spec?.extraction?.enabled && spec.extraction.fields.length);
  const captured = useCaptured(view.status === "ended" ? view.callId : null, wantsCapture);

  const last = view.lines.filter((l) => l.kind === "turn").at(-1);
  const mode: Mode =
    view.status === "idle" ? (voiceWaiting ? "waking" : "ready")
    : view.status === "connecting" ? "connecting"
    : view.status === "ended" ? "ended"
    : view.status === "error" ? "error"
    : view.agentSpeaking || view.agentDraft ? "speaking"
    : view.callerSpeaking || view.partial ? "listening"
    : last?.kind === "turn" && last.speaker === "caller" ? "thinking"
    : "your-turn";

  const agentLine = view.agentDraft || [...view.lines].reverse().find((l) => l.kind === "turn" && l.speaker === "agent");
  const callerLine = view.partial ? `${view.partial}…` : [...view.lines].reverse().find((l) => l.kind === "turn" && l.speaker === "caller");
  const lineText = (l: typeof agentLine | typeof callerLine) => (typeof l === "string" ? l : l && l.kind === "turn" ? l.text : "");
  const active = view.status === "live" || view.status === "connecting";

  const send = (e: FormEvent) => {
    e.preventDefault();
    sendText(text);
    setText("");
  };

  return (
    <main className="jv" data-mode={mode}>
      <header className="jv-top">
        <Link to={`/app/agents/${id}`} className="jv-back" onClick={() => active && hangup()}>← Back to the builder</Link>
        <span className="jv-name">{agent.data?.name ?? ""}{useDraft ? " · draft" : " · live version"}</span>
      </header>

      <section className="jv-stage" aria-live="polite">
        <button
          type="button"
          className="jv-orb"
          aria-label={mode === "ready" || mode === "ended" ? "Start the call" : LABEL[mode]}
          disabled={!(mode === "ready" || mode === "ended" || mode === "error")}
          onClick={() => void begin()}
        >
          <span className="jv-ring" aria-hidden />
          <span className="jv-ring jv-ring--2" aria-hidden />
          <span className="jv-core" aria-hidden />
        </button>
        <p className="jv-mode" role="status">{LABEL[mode]}</p>
        {mode === "waking" ? <p className="jv-hint">The voice sleeps when nobody calls. The first call after a break takes a minute or two.</p> : null}
        {voice === "failed" && view.status === "idle" ? <p className="jv-hint">The voice didn't wake up. You can still start the call and type.</p> : null}

        <div className="jv-captions">
          {lineText(agentLine) ? <p className="jv-agent">{lineText(agentLine)}</p> : null}
          {lineText(callerLine) ? <p className="jv-caller">You: {lineText(callerLine)}</p> : null}
        </div>

        {view.micError && active ? <p className="jv-hint">{view.micError} Use “Type” below.</p> : null}
        {view.status === "error" && view.error ? <p className="jv-hint">{view.error}</p> : null}
        {view.status === "ended" ? (
          <div className="jv-end">
            {view.outcome || view.summary ? <p>{[view.outcome ? outcomeLabel(view.outcome) : "", view.summary].filter(Boolean).join(". ")}</p> : null}
            <div className="jv-acts">
              <button type="button" className="jv-btn jv-btn--primary" onClick={() => void begin()}>Call again</button>
              {view.callId ? <Link className="jv-btn" to={`/app/calls/${view.callId}`}>See the call details</Link> : null}
              <Link className="jv-btn" to={`/app/agents/${id}`}>Back to the builder</Link>
            </div>
            {captured ? (
              <div className="jv-captured">
                <ExtractionCard data={captured.data} callNumber={captured.number} error={captured.error} />
              </div>
            ) : null}
          </div>
        ) : null}
      </section>

      <footer className="jv-bar">
        {active ? (
          <>
            {typing ? (
              <form className="jv-type" onSubmit={send}>
                <label className="visually-hidden" htmlFor="jv-say">Type what you want to say</label>
                <input id="jv-say" autoFocus placeholder="Type, then Enter" value={text} onChange={(e) => setText(e.target.value)} disabled={view.status !== "live"} />
              </form>
            ) : null}
            <button type="button" className="jv-btn" aria-pressed={view.muted} onClick={() => setMuted(!view.muted)}>{view.muted ? "Unmute" : "Mute"}</button>
            <button type="button" className="jv-btn" aria-pressed={typing} onClick={() => setTyping(!typing)}>Type</button>
            <button type="button" className="jv-btn jv-btn--end" onClick={hangup}>Hang up</button>
          </>
        ) : (
          <span className="jv-foot">Free test call: your browser is the phone.</span>
        )}
      </footer>
    </main>
  );
}
