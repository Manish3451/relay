// Calls happening now. A snapshot from GET /v1/live, then a server-sent event stream keeps it current:
//   call_started → a new row · line → a transcript line · state → the flow step · tool · call_ended → row leaves
// EventSource cannot send headers, so the login token and org go in the query string (CONTRACTS.md).
import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router";

import { callsApi } from "../../api/calls";
import { authToken, currentOrgId, withQuery } from "../../api/client";
import type { LiveCall, LiveLine } from "../../api/types";
import { AgentCallRows } from "../../components/AgentCallRows";
import { Line } from "../../components/trace";
import { Async, Empty, HeadRow, PanelBox, Tag } from "../../components/ui";
import { fmtDuration, fmtMs, fmtOffset, fmtPhone, titleCase } from "../../lib/format";
import { useApi } from "../../lib/useApi";

const FLOW = ["greet", "identify", "collect", "confirm", "act", "close"];
type Feed = Record<string, (LiveLine & { kind?: "tool" })[]>;

export function Live() {
  const live = useApi(() => callsApi.live(), []);
  const [feed, setFeed] = useState<Feed>({});
  const [picked, setPicked] = useState<string | null>(null);
  const [connected, setConnected] = useState(false);
  const [, tick] = useState(0);
  const { setData, refetch } = live;

  useEffect(() => {
    const id = window.setInterval(() => tick((n) => n + 1), 1000); // the running call timers
    return () => window.clearInterval(id);
  }, []);

  useEffect(() => {
    let source: EventSource | null = null;
    let closed = false;
    void (async () => {
      const token = await authToken();
      if (closed) return;
      source = new EventSource(withQuery("/v1/live/stream", { access_token: token, org_id: currentOrgId() }));
      source.onopen = () => setConnected(true);
      source.onerror = () => setConnected(false); // EventSource reconnects by itself
      const on = <T,>(name: string, fn: (d: T) => void) =>
        source?.addEventListener(name, (e) => fn(JSON.parse((e as MessageEvent<string>).data) as T));
      on<LiveCall>("call_started", (c) => {
        setData((d) => ({ items: [c, ...(d?.items ?? []).filter((x) => x.id !== c.id)] }));
      });
      on<{ call_id: string; speaker: "agent" | "caller"; text: string; state: string; at_ms: number }>("line", (l) => {
        setFeed((f) => ({ ...f, [l.call_id]: [...(f[l.call_id] ?? []), { speaker: l.speaker, text: l.text, at_ms: l.at_ms }] }));
        setData((d) => ({ items: (d?.items ?? []).map((c) => (c.id === l.call_id ? { ...c, state: l.state } : c)) }));
      });
      on<{ call_id: string; state: string }>("state", (s) => {
        setData((d) => ({ items: (d?.items ?? []).map((c) => (c.id === s.call_id ? { ...c, state: s.state } : c)) }));
      });
      on<{ call_id: string; tool: string; ok: boolean }>("tool", (t) => {
        setFeed((f) => ({ ...f, [t.call_id]: [...(f[t.call_id] ?? []), { speaker: "agent", kind: "tool", text: `${t.tool} ${t.ok ? "ok" : "failed"}`, at_ms: -1 }] }));
      });
      on<{ call_id: string; outcome: string | null }>("call_ended", (e) => {
        setData((d) => ({ items: (d?.items ?? []).filter((c) => c.id !== e.call_id) }));
      });
    })();
    // the stream only carries changes: refresh the snapshot now and then in case one was missed
    const resync = window.setInterval(() => void refetch(), 30_000);
    return () => {
      closed = true;
      source?.close();
      window.clearInterval(resync);
    };
  }, [setData, refetch]);

  const calls = useMemo(() => live.data?.items ?? [], [live.data]);
  const current = calls.find((c) => c.id === picked) ?? calls[0];

  return (
    <>
      <HeadRow
        title="Live calls"
        sub={calls.length ? `${calls.length} call${calls.length === 1 ? "" : "s"} right now. Updates as they happen.` : "Nobody is on a call right now."}
        actions={<Tag tone={connected ? "live" : "off"}>{connected ? "Live" : "Connecting"}</Tag>}
      />
      <h2 className="sectionlabel">Start a call</h2>
      <AgentCallRows />
      <h2 className="sectionlabel">On a call now</h2>
      <Async state={live} empty={(d) => (d.items.length ? null : (
        <Empty title="No live calls">
          Calls appear here the moment they start, with their transcript and flow step.
        </Empty>
      ))}>
        {() => (
          <div className="two" style={{ gridTemplateColumns: "minmax(0,1fr) minmax(0,2fr)" }}>
            <div className="panelbox">
              <div className="tablewrap">
                <table className="t">
                  <thead><tr><th>Call</th><th>State</th><th className="fig">Time</th></tr></thead>
                  <tbody>
                    {calls.map((c) => (
                      <tr key={c.id} className="go" onClick={() => setPicked(c.id)} aria-selected={current?.id === c.id}>
                        <td>
                          <a href={`#call-${c.id}`} onClick={(e) => { e.preventDefault(); setPicked(c.id); }}>{c.contact_name || fmtPhone(c.direction === "inbound" ? c.from_number : c.to_number) || `Call ${c.number}`}</a>
                          <span className="sub">{c.agent_name}, {c.direction}{c.is_test ? ", test" : ""}</span>
                        </td>
                        <td><Tag tone={c.state === "transfer" ? "warn" : "live"}>{titleCase(c.state)}</Tag></td>
                        <td className="fig">{fmtDuration(Date.now() - new Date(c.started_at).getTime())}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
            {current ? (
              <PanelBox
                title={`${current.contact_name || fmtPhone(current.from_number) || `Call ${current.number}`}, ${current.agent_name ?? ""}`}
                right={<Tag tone="live">{titleCase(current.state)}, {fmtDuration(Date.now() - new Date(current.started_at).getTime())}</Tag>}
              >
                <div className="steps">
                  {FLOW.map((s) => <span key={s} aria-current={current.state === s ? "step" : undefined}>{titleCase(s)}</span>)}
                  {!FLOW.includes(current.state) ? <span aria-current="step">{titleCase(current.state)}</span> : null}
                </div>
                <div className="transcript" aria-live="polite">
                  {[...current.last_lines, ...(feed[current.id] ?? [])].map((l, i) =>
                    "kind" in l && l.kind === "tool" ? (
                      <Line key={i} ts="" who="Tool" cls="event">{l.text}</Line>
                    ) : (
                      <Line key={i} ts={l.at_ms >= 0 ? fmtOffset(l.at_ms) : ""} who={l.speaker === "agent" ? "Agent" : "Caller"} cls={l.speaker}>{l.text}</Line>
                    ),
                  )}
                </div>
                <div className="wf-legend"><span>Last turn: {fmtMs(current.last_first_audio_ms)} to first audio</span></div>
                <div style={{ display: "flex", gap: 8 }}>
                  <Link className="btn btn--card btn--sm" to={`/app/calls/${current.id}`}>Open the trace</Link>
                </div>
              </PanelBox>
            ) : null}
          </div>
        )}
      </Async>
    </>
  );
}
