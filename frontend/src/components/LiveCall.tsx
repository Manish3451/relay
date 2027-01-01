// A call in the browser: start it, talk (or type), watch every turn, tool and timing arrive, hang up.
// Used by the agent builder's test call, onboarding, and the outbound "pretend phone".
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";

import type { CallTicket } from "../api/types";
import { fmtMs, fmtOffset, titleCase } from "../lib/format";
import { useCallSession, type CallLine } from "../lib/useCallSession";
import { useSpeechReady } from "../lib/useSpeechReady";
import { outcomeLabel } from "./status";
import { Legend, Line, StageBar } from "./trace";

const FLOW = ["greet", "identify", "collect", "confirm", "act", "close"];

export function LiveCall({ getTicket, startLabel = "Start test call", autoStart = false, onEnded }: {
  getTicket: () => Promise<CallTicket>;
  startLabel?: string;
  autoStart?: boolean;
  onEnded?: (callId: string | null) => void;
}) {
  const { view, start, sendText, hangup, setMuted } = useCallSession();
  const [text, setText] = useState("");
  const endRef = useRef<HTMLDivElement>(null);
  const started = useRef(false);
  const { state: voice, ensure } = useSpeechReady();
  const voiceWaiting = voice === "checking" || voice === "waking";
  // Check the voice again right before the call: the page may have sat open while the GPU fell asleep.
  const call = useCallback(async () => {
    await ensure();
    void start(getTicket);
  }, [ensure, start, getTicket]);

  useEffect(() => {
    if (autoStart && !voiceWaiting && !started.current) {
      started.current = true;
      void call();
    }
  }, [autoStart, voiceWaiting, call]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ block: "nearest" });
  }, [view.lines.length, view.partial, view.agentDraft]);

  const ended = view.status === "ended";
  useEffect(() => {
    if (ended) onEnded?.(view.callId);
  }, [ended, onEnded, view.callId]);

  const send = (e: FormEvent) => {
    e.preventDefault();
    sendText(text);
    setText("");
  };

  const active = view.status === "live" || view.status === "connecting";
  const lastLatency = Object.values(view.latency).at(-1);

  return (
    <div className="livecall">
      {!active ? (
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
          <button type="button" className="btn btn--ink" onClick={() => void call()} disabled={voiceWaiting}>
            {voiceWaiting ? "Waking the voice…" : view.status === "idle" ? startLabel : "Call again"}
          </button>
          <span className="small muted" role="status">
            {voice === "waking"
              ? "The voice sleeps when nobody calls. The first call after a break takes a minute or two to wake it."
              : voice === "failed"
                ? "The voice didn't wake up. You can still call and type; the agent may be silent."
                : "The browser is the phone. Allow the microphone, or type."}
          </span>
        </div>
      ) : null}

      {view.status !== "idle" ? (
        <>
          <div className="steps" aria-label="Flow state">
            {FLOW.map((s) => (
              <span key={s} aria-current={view.state === s ? "step" : undefined}>
                {titleCase(s)}
              </span>
            ))}
            {!FLOW.includes(view.state) ? <span aria-current="step">{titleCase(view.state)}</span> : null}
          </div>

          <div className="notice" role="status">
            {view.status === "connecting" ? "Connecting…" : null}
            {view.status === "live" ? (
              <>
                State now: <b>{titleCase(view.state)}</b>.{" "}
                {lastLatency ? `Last turn ${fmtMs(lastLatency.first_audio_ms)} to first audio.` : "Waiting for the first turn."}
                {view.callerSpeaking ? " Hearing you…" : ""}
              </>
            ) : null}
            {ended ? (
              <>
                Call ended{view.outcome ? `: ${outcomeLabel(view.outcome)}` : ""}. {view.summary}
              </>
            ) : null}
            {view.status === "error" ? <span className="err">{view.error}</span> : null}
          </div>
          {view.micError ? <p className="err">{view.micError}</p> : null}
          {view.error && view.status !== "error" ? <p className="err">{view.error}</p> : null}

          <div className="transcript livecall-lines" aria-live="polite">
            {view.lines.map((l) => (
              <CallLineView key={l.key} line={l} latency={l.kind === "turn" ? view.latency[l.idx] : undefined} />
            ))}
            {view.agentDraft ? <Line ts="" who="Agent" cls="agent partial">{view.agentDraft}</Line> : null}
            {view.partial ? <Line ts="" who="Caller" cls="partial">{view.partial}…</Line> : null}
            <div ref={endRef} />
          </div>
          {Object.keys(view.latency).length ? <Legend /> : null}

          {active ? (
            <form className="livecall-input" onSubmit={send}>
              <label className="visually-hidden" htmlFor="say">Type what the caller says</label>
              <input id="say" className="input" placeholder="Type as the caller, then Enter" value={text} onChange={(e) => setText(e.target.value)} disabled={view.status !== "live"} />
              <button type="submit" className="btn btn--card btn--sm" disabled={view.status !== "live" || !text.trim()}>
                Say
              </button>
              <button type="button" className="btn btn--card btn--sm" onClick={() => setMuted(!view.muted)} aria-pressed={view.muted}>
                {view.muted ? "Unmute" : "Mute"}
              </button>
              <button type="button" className="btn btn--danger btn--sm" onClick={hangup}>
                Hang up
              </button>
            </form>
          ) : null}
          {ended && view.outcome ? <span className="pressed" style={{ justifySelf: "end", fontSize: "var(--text-lg)" }}>{outcomeLabel(view.outcome)}</span> : null}
        </>
      ) : null}
    </div>
  );
}

function CallLineView({ line, latency }: { line: CallLine; latency?: Parameters<typeof StageBar>[0]["stages"] }) {
  const ts = fmtOffset(line.at);
  if (line.kind === "tool") {
    return (
      <Line ts={ts} who="Tool" cls="event">
        {line.tool} {line.ok ? "ok" : "failed"}, {line.ms} ms{" "}
        <span className="muted">{summarise(line.output)}</span>
      </Line>
    );
  }
  if (line.kind === "barge") {
    return (
      <Line ts={ts} who="Event" cls="event">
        barge-in: the agent stopped; history cut to what you heard{line.heard ? ` (“${line.heard}”)` : ""}
      </Line>
    );
  }
  return (
    <>
      <Line ts={ts} who={line.speaker === "agent" ? "Agent" : "Caller"} cls={line.speaker}>
        {line.text}
      </Line>
      {latency && line.speaker === "agent" ? (
        <div className="line">
          <span />
          <span className="who fig">{fmtMs(latency.first_audio_ms)}</span>
          <StageBar stages={latency} />
        </div>
      ) : null}
    </>
  );
}

function summarise(out: Record<string, unknown>): string {
  if (typeof out.error === "string") return String(out.message ?? out.error);
  if (Array.isArray(out.slots)) return `${out.slots.length} slots`;
  if (typeof out.booking_id === "string") return `booking ${out.booking_id.slice(0, 8)}`;
  return "";
}
