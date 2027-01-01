// One browser call, start to end (the WebSocket protocol is in docs/CONTRACTS.md, "WS /ws/call/{token}").
//
//   start(getTicket) ─► POST test-call / answer ─► {ws_url} ─► WebSocket
//        mic ─► 20 ms PCM16 frames (binary) ──────────────────────────────►  server: VAD, STT, agent, TTS
//        speaker ◄─ PCM16 24 kHz chunks (binary) ◄─────────────────────────
//        events  ◄─ JSON: partial, turn, tool, state, latency, barge_in, ended
//
// Barge-in is handled twice on purpose: the page stops the agent's audio the moment the mic is loud while the
// agent speaks (no network wait), and the server's own barge_in event flushes again and cuts the history.
import { useCallback, useEffect, useRef, useState } from "react";

import type { CallEvent, CallTicket, LatencyEvent, Outcome } from "../api/types";
import { Mic, MicError } from "./audio/mic";
import { Player } from "./audio/player";
import { toApiError } from "./useApi";

export type CallLine =
  | { kind: "turn"; key: string; idx: number; speaker: "agent" | "caller"; text: string; state: string; at: number }
  | { kind: "tool"; key: string; tool: string; ok: boolean; ms: number; input: Record<string, unknown>; output: Record<string, unknown>; at: number }
  | { kind: "barge"; key: string; heard: string; at: number };

export type CallStatus = "idle" | "connecting" | "live" | "ended" | "error";

export type CallView = {
  status: CallStatus;
  callId: string | null;
  lines: CallLine[];
  partial: string;
  agentDraft: string; // the agent sentence being spoken right now
  state: string;
  latency: Record<number, LatencyEvent>;
  outcome: Outcome | null;
  summary: string;
  error: string | null;
  micError: string | null;
  callerSpeaking: boolean;
  agentSpeaking: boolean; // the agent's audio is playing right now (drives the orb on the call page)
  muted: boolean;
};

const BARGE_RMS = 0.04; // loudness of a 20 ms frame that counts as talking over the agent
const BARGE_FRAMES = 6; // 120 ms of it in a row

const initial: CallView = {
  status: "idle",
  callId: null,
  lines: [],
  partial: "",
  agentDraft: "",
  state: "greet",
  latency: {},
  outcome: null,
  summary: "",
  error: null,
  micError: null,
  callerSpeaking: false,
  agentSpeaking: false,
  muted: false,
};

function wsUrl(path: string): string {
  if (/^wss?:\/\//.test(path)) return path;
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${proto}//${window.location.host}${path}`;
}

export function useCallSession() {
  const [view, setView] = useState<CallView>(initial);
  const ws = useRef<WebSocket | null>(null);
  const mic = useRef<Mic | null>(null);
  const player = useRef<Player | null>(null);
  const startedAt = useRef(0);
  const loud = useRef(0);
  const muted = useRef(false);
  const seq = useRef(0);

  const patch = useCallback((p: Partial<CallView> | ((v: CallView) => Partial<CallView>)) => {
    setView((v) => ({ ...v, ...(typeof p === "function" ? p(v) : p) }));
  }, []);

  const teardown = useCallback(() => {
    mic.current?.stop();
    mic.current = null;
    player.current?.close();
    player.current = null;
    const sock = ws.current;
    ws.current = null;
    if (sock && sock.readyState <= WebSocket.OPEN) sock.close(1000, "hangup");
  }, []);

  useEffect(() => teardown, [teardown]);

  const onEvent = useCallback(
    (ev: CallEvent) => {
      const at = Date.now() - startedAt.current;
      const key = () => `${++seq.current}`;
      switch (ev.type) {
        case "ready":
          player.current?.setRate(ev.sample_rate_out);
          patch({ status: "live", callId: ev.call_id });
          break;
        case "vad":
          patch({ callerSpeaking: ev.speaking });
          break;
        case "partial":
          patch({ partial: ev.text });
          break;
        case "agent_text":
          patch((v) => ({ agentDraft: ev.final ? "" : v.agentDraft + ev.text }));
          break;
        case "turn":
          patch((v) => ({
            lines: [...v.lines, { kind: "turn", key: key(), idx: ev.idx, speaker: ev.speaker, text: ev.text, state: ev.state, at }],
            partial: ev.speaker === "caller" ? "" : v.partial,
            agentDraft: ev.speaker === "agent" ? "" : v.agentDraft,
            state: ev.state,
          }));
          break;
        case "tool":
          patch((v) => ({
            lines: [...v.lines, { kind: "tool", key: key(), tool: ev.tool, ok: ev.ok, ms: ev.ms, input: ev.input, output: ev.output, at }],
          }));
          break;
        case "state":
          patch({ state: ev.state });
          break;
        case "barge_in":
          player.current?.flush();
          patch((v) => ({ lines: [...v.lines, { kind: "barge", key: key(), heard: ev.heard_text, at }], agentDraft: "" }));
          break;
        case "latency":
          patch((v) => ({ latency: { ...v.latency, [ev.idx]: ev } }));
          break;
        case "ended":
          patch({ status: "ended", outcome: ev.outcome, summary: ev.summary });
          mic.current?.stop();
          mic.current = null;
          break;
        case "error":
          patch({ error: ev.message });
          break;
      }
    },
    [patch],
  );

  const start = useCallback(
    async (getTicket: () => Promise<CallTicket>, opts: { withMic?: boolean } = {}) => {
      teardown();
      setView({ ...initial, status: "connecting" });
      startedAt.current = Date.now();
      seq.current = 0;
      const out = new Player();
      player.current = out;
      await out.resume(); // inside the click that started the call, so the browser allows sound

      let ticket: CallTicket;
      try {
        ticket = await getTicket();
      } catch (e) {
        patch({ status: "error", error: toApiError(e).message });
        out.close();
        player.current = null;
        return;
      }

      const sock = new WebSocket(wsUrl(ticket.ws_url));
      sock.binaryType = "arraybuffer";
      ws.current = sock;
      patch({ callId: ticket.call_id });

      sock.onmessage = (m: MessageEvent<ArrayBuffer | string>) => {
        if (typeof m.data === "string") {
          try {
            onEvent(JSON.parse(m.data) as CallEvent);
          } catch {
            // a malformed event is ignored rather than ending the call
          }
        } else {
          player.current?.push(m.data);
        }
      };
      sock.onerror = () => patch({ error: "The call connection failed." });
      sock.onclose = (e) => {
        mic.current?.stop();
        mic.current = null;
        patch((v) => (v.status === "ended" ? {} : { status: e.code === 1000 ? "ended" : "error", error: v.error ?? (e.code === 1000 ? null : "The call was disconnected.") }));
      };

      sock.onopen = async () => {
        if (opts.withMic === false) return;
        const m = new Mic();
        try {
          await m.start(({ pcm, rms }) => {
            if (muted.current || sock.readyState !== WebSocket.OPEN) return;
            sock.send(pcm);
            loud.current = rms > BARGE_RMS ? loud.current + 1 : 0;
            if (loud.current === BARGE_FRAMES && player.current?.playing) player.current.flush();
          });
          mic.current = m;
        } catch (e) {
          patch({ micError: e instanceof MicError ? e.message : "The microphone could not start. You can still type." });
        }
      };
    },
    [onEvent, patch, teardown],
  );

  const sendText = useCallback((text: string) => {
    const sock = ws.current;
    if (!sock || sock.readyState !== WebSocket.OPEN || !text.trim()) return;
    player.current?.flush(); // typing while the agent talks is a barge-in too
    sock.send(JSON.stringify({ type: "text", text: text.trim() }));
  }, []);

  const hangup = useCallback(() => {
    const sock = ws.current;
    if (sock && sock.readyState === WebSocket.OPEN) sock.send(JSON.stringify({ type: "hangup" }));
    mic.current?.stop();
    mic.current = null;
    player.current?.flush();
    window.setTimeout(teardown, 1500); // give the server a moment to send "ended" with the outcome
  }, [teardown]);

  const setMuted = useCallback(
    (m: boolean) => {
      muted.current = m;
      patch({ muted: m });
    },
    [patch],
  );

  // is the agent's audio playing? checked 10 times a second while the call is live; state changes only on a flip
  const live = view.status === "live";
  useEffect(() => {
    if (!live) return;
    const t = window.setInterval(() => {
      const on = player.current?.playing ?? false;
      setView((v) => (v.agentSpeaking === on ? v : { ...v, agentSpeaking: on }));
    }, 100);
    return () => {
      window.clearInterval(t);
      setView((v) => (v.agentSpeaking ? { ...v, agentSpeaking: false } : v));
    };
  }, [live]);

  return { view, start, sendText, hangup, setMuted };
}
