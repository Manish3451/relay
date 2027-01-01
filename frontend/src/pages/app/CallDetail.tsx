// One call's full trace: the latency waterfall per agent turn, the transcript with each tool run in place,
// the outcome, every tool's input and output, and what happened after the call.
import { Fragment, useState, type ReactNode } from "react";
import { Link, useParams } from "react-router";

import { callsApi } from "../../api/calls";
import type { CallDetail as Detail, ToolRun, Turn } from "../../api/types";
import { ExtractionCard } from "../../components/ExtractionCard";
import { OutcomeTag, outcomeLabel } from "../../components/status";
import { Legend, Line, Waterfall, hasStages, percentile } from "../../components/trace";
import { ErrorState, HeadRow, KV, Loading, PanelBox, Tag } from "../../components/ui";
import { useCrumb } from "../../lib/crumb";
import { fmtDuration, fmtMs, fmtOffset, fmtPhone, fmtWhen, titleCase } from "../../lib/format";
import { usePolling, useApi } from "../../lib/useApi";

export function CallDetail() {
  const { id = "" } = useParams();
  const call = useApi(() => callsApi.get(id), [id]);
  useCrumb(call.data ? `Call ${call.data.number}` : undefined);
  usePolling(call.refetch, 3000, call.data?.status === "live");

  if (call.error && !call.data) return <ErrorState error={call.error} retry={() => void call.refetch()} />;
  if (!call.data) return <Loading />;
  return <View c={call.data} />;
}

function View({ c }: { c: Detail }) {
  const who = c.contact_name || fmtPhone(c.direction === "inbound" ? c.from_number : c.to_number) || "Unknown caller";
  const agentTurns = c.turns.filter((t) => t.speaker === "agent" && hasStages(t));
  const audio = agentTurns.map((t) => t.first_audio_ms).filter((v): v is number => v != null);
  const p95 = percentile(audio, 95);
  const p50 = percentile(audio, 50);
  const path = c.turns.reduce<string[]>((acc, t) => (acc.at(-1) === t.state ? acc : [...acc, t.state]), []);
  const interruptions = c.turns.filter((t) => t.interrupted).length;
  const extractRun = c.tool_runs.find((r) => r.tool === "postcall.extract");
  const runsByTurn = new Map<number, ToolRun[]>();
  const orphanRuns: ToolRun[] = [];
  for (const r of c.tool_runs) {
    if (r.turn_idx == null) orphanRuns.push(r);
    else runsByTurn.set(r.turn_idx, [...(runsByTurn.get(r.turn_idx) ?? []), r]);
  }

  return (
    <>
      <HeadRow
        title={<>{who} <OutcomeTag outcome={c.outcome} live={c.status === "live"} /></>}
        sub={`Call ${c.number}. ${titleCase(c.direction)} ${c.direction === "inbound" ? "to" : "from"} ${c.agent_name ?? "a deleted agent"}, ${fmtWhen(c.started_at)}, ${fmtDuration(c.duration_ms)}.${c.is_test ? " Test call." : ""}`}
        actions={c.contact_id ? <Link className="btn btn--card" to={`/app/contacts?id=${c.contact_id}`}>Open contact</Link> : null}
      />
      <div className="two">
        <div style={{ display: "grid", gap: "var(--space-lg)" }}>
          <PanelBox title="Latency per turn" right={<span className="small muted">{audio.length ? `P95 ${fmtMs(p95)}, median ${fmtMs(p50)}` : "no timed turns"}</span>}>
            {agentTurns.length ? (
              <>
                <Waterfall rows={agentTurns.map((t) => ({ label: `T${t.idx} ${shorten(previousCaller(c.turns, t.idx) ?? t.state)}`, stages: t }))} />
                <Legend />
                <p className="hint">Each bar starts when the caller stops talking and ends at the agent’s first sound. Stage times are measured on the server for this call.</p>
              </>
            ) : (
              <p className="small muted">No agent turn has stage timings yet (typed test turns have no hearing stage, the greeting has no caller before it).</p>
            )}
          </PanelBox>
          <PanelBox title="Transcript">
            {c.turns.length ? (
              <div className="transcript">
                {c.turns.map((t) => (
                  <Fragment key={t.idx}>
                    <Line ts={fmtOffset(t.at_ms)} who={t.speaker === "agent" ? "Agent" : "Caller"} cls={t.speaker}>
                      {t.interrupted && t.heard_text != null ? (
                        <>
                          <span>{t.heard_text}</span> <span className="cut">{t.text.slice(t.heard_text.length).trim()}</span>
                        </>
                      ) : t.text}
                    </Line>
                    {t.interrupted ? <Line ts={fmtOffset(t.at_ms)} who="Event" cls="event">barge-in: history cut to what the caller heard</Line> : null}
                    {(runsByTurn.get(t.idx) ?? []).map((r) => (
                      <Line key={r.id} ts="" who="Tool" cls="event">{r.tool}, {r.ok ? "ok" : `failed: ${r.error ?? "error"}`}, {r.ms} ms</Line>
                    ))}
                  </Fragment>
                ))}
              </div>
            ) : <p className="small muted">Nothing was said on this call.</p>}
          </PanelBox>
        </div>
        <div style={{ display: "grid", gap: "var(--space-lg)" }}>
          <article className="stock slip">
            <div className="slip-head">
              <b>Outcome</b>
              <span className="small muted">{c.status === "live" ? "call in progress" : c.outcome ? outcomeLabel(c.outcome) : "no outcome recorded"}</span>
            </div>
            {c.summary ? <p className="small">{c.summary}</p> : null}
            <KV rows={[
              ["Flow path", path.join(", ") || "n/a"],
              ["Interruptions", String(interruptions)],
              ["Turns", String(c.turn_count)],
              ["Channel", titleCase(c.channel)],
              ...(c.booking_ids.length ? [["Bookings", <Link key="b" to="/app/bookings">{c.booking_ids.length} made</Link>] as [string, ReactNode]] : []),
            ]} />
            {c.outcome ? <span className="pressed" style={{ position: "static", justifySelf: "end" }}>{outcomeLabel(c.outcome)}</span> : null}
          </article>
          {c.extraction || extractRun ? (
            <ExtractionCard data={c.extraction} callNumber={c.number} error={extractRun && !extractRun.ok ? extractRun.error : null} />
          ) : null}
          <ToolRuns runs={[...c.tool_runs]} extra={orphanRuns.length} />
          <PanelBox title="After the call" bodyless>
            {c.messages.length ? (
              <div className="tablewrap">
                <table className="t">
                  <thead><tr><th>Message</th><th>To</th><th>Status</th></tr></thead>
                  <tbody>
                    {c.messages.map((m) => (
                      <tr key={m.id}>
                        <td>{m.channel.toUpperCase()}<span className="sub">{m.body}</span></td>
                        <td>{m.channel === "sms" ? fmtPhone(m.to) : m.to}</td>
                        <td><Tag tone={m.status === "sent" ? "ok" : m.status === "failed" ? "bad" : "off"}>{m.status === "logged_not_sent" ? "Logged, not sent" : titleCase(m.status)}</Tag></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : <div className="body"><p className="small muted">No messages were sent for this call.</p></div>}
          </PanelBox>
        </div>
      </div>
    </>
  );
}

function ToolRuns({ runs, extra }: { runs: ToolRun[]; extra: number }) {
  const [open, setOpen] = useState<string | null>(null);
  return (
    <PanelBox title="Tool runs" right={extra ? <span className="small muted">{extra} after the call</span> : undefined} bodyless>
      {runs.length ? (
        <div className="tablewrap">
          <table className="t">
            <thead><tr><th>Tool</th><th>Result</th><th className="fig">ms</th></tr></thead>
            <tbody>
              {runs.map((r) => (
                <Fragment key={r.id}>
                  <tr className="go" onClick={() => setOpen(open === r.id ? null : r.id)}>
                    <td>
                      <button type="button" className="linkbtn mono" aria-expanded={open === r.id} style={{ marginTop: 0 }}>{r.tool}</button>
                      <span className="sub">{r.state}</span>
                    </td>
                    <td>{r.ok ? <Tag tone="ok">ok</Tag> : <Tag tone="bad">{r.error ?? "failed"}</Tag>}{r.idempotency_key ? <span className="sub mono">key {r.idempotency_key.slice(0, 8)}…</span> : null}</td>
                    <td className="fig">{r.ms}</td>
                  </tr>
                  {open === r.id ? (
                    <tr>
                      <td colSpan={3}>
                        <div className="halves">
                          <div><span className="lbl">Input</span><pre className="json">{JSON.stringify(r.input, null, 2)}</pre></div>
                          <div><span className="lbl">Output</span><pre className="json">{JSON.stringify(r.output, null, 2)}</pre></div>
                        </div>
                      </td>
                    </tr>
                  ) : null}
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>
      ) : <div className="body"><p className="small muted">No tools were called.</p></div>}
    </PanelBox>
  );
}

function previousCaller(turns: Turn[], idx: number): string | undefined {
  for (let i = turns.length - 1; i >= 0; i--) {
    const t = turns[i];
    if (t && t.idx < idx && t.speaker === "caller") return t.text;
  }
  return undefined;
}

function shorten(s: string): string {
  return s.length > 22 ? `${s.slice(0, 21)}…` : s;
}
