// The dashboard numbers, all computed by the server from real call, turn and tool rows (GET /v1/analytics).
// An organisation with no calls sees zeros and empty charts, never sample data.
import { useMemo, useState } from "react";
import { Bar, BarChart, CartesianGrid, Legend as ChartLegend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { agentsApi } from "../../api/agents";
import { analyticsApi } from "../../api/platform";
import type { Analytics as Data } from "../../api/types";
import { outcomeLabel } from "../../components/status";
import { Async, Empty, Groove, HeadRow, PanelBox, SelectField, Stats } from "../../components/ui";
import { addDays, fmtDuration, fmtInt, fmtMs, fmtPct, isoDate } from "../../lib/format";
import { useApi } from "../../lib/useApi";

type Range = "7" | "14" | "30";

function cssVar(name: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || "#888";
}

export function Analytics() {
  const [range, setRange] = useState<Range>("14");
  const [agentId, setAgentId] = useState("");
  const agents = useApi(() => agentsApi.list(), []);
  const { from, to } = useMemo(() => {
    const end = addDays(new Date(), 1);
    return { from: isoDate(addDays(end, -Number(range))), to: isoDate(end) };
  }, [range]);
  const data = useApi(() => analyticsApi.get({ from, to, agent_id: agentId || undefined }), [from, to, agentId]);

  return (
    <>
      <HeadRow
        title="Analytics"
        sub={`Last ${range} days, ${agentId ? agents.data?.find((a) => a.id === agentId)?.name ?? "one agent" : "all agents"}. Test calls included.`}
        actions={
          <>
            <SelectField label="Agent" value={agentId} onChange={(e) => setAgentId(e.target.value)}>
              <option value="">All agents</option>
              {(agents.data ?? []).map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
            </SelectField>
            <Groove label="Range" value={range} onChange={setRange} options={[["7", "7 days"], ["14", "14 days"], ["30", "30 days"]]} />
          </>
        }
      />
      <Async state={data}>{(d) => <Body d={d} />}</Async>
    </>
  );
}

function Body({ d }: { d: Data }) {
  const t = d.totals;
  const colors = useMemo(() => ({ llm: cssVar("--stage-llm"), stt: cssVar("--stage-stt"), tts: cssVar("--stage-tts"), rule: cssVar("--color-rule"), muted: cssVar("--color-muted") }), []);
  const daily = d.daily.map((x) => ({ ...x, other: Math.max(0, x.calls - x.booked - x.transferred), day: x.date.slice(5) }));
  const stages: [string, number | null][] = [["silence window", d.latency.vad], ["hearing", d.latency.stt], ["tool", d.latency.tool], ["thinking", d.latency.llm], ["speaking", d.latency.tts]];
  const maxStage = Math.max(1, ...stages.map(([, v]) => v ?? 0));
  const outcomeTotal = d.outcomes.reduce((s, o) => s + o.count, 0);

  return (
    <>
      <Stats items={[
        ["Calls", fmtInt(t.calls)],
        ["Answered", fmtPct(t.answered_rate)],
        ["Booked", `${fmtInt(t.booked)} (${fmtPct(t.booking_rate)})`],
        ["Avg length", fmtDuration(t.avg_duration_ms)],
        ["P95 first audio", fmtMs(t.p95_first_audio_ms)],
        ["Tool success", fmtPct(t.tool_success_rate, 1)],
        ["Transferred", fmtInt(t.transferred)],
      ]} />
      {!t.calls ? <Empty title="No calls in this range">Make a test call from an agent; its numbers show up here at once.</Empty> : (
        <>
          <div className="two">
            <PanelBox title="Calls per day">
              <div className="chart" role="img" aria-label="Calls per day: booked, transferred and other">
                <ResponsiveContainer>
                  <BarChart data={daily} margin={{ top: 8, right: 8, bottom: 0, left: -20 }}>
                    <CartesianGrid vertical={false} stroke={colors.rule} />
                    <XAxis dataKey="day" tick={{ fontSize: 11, fill: colors.muted }} tickLine={false} axisLine={{ stroke: colors.rule }} />
                    <YAxis allowDecimals={false} tick={{ fontSize: 11, fill: colors.muted }} tickLine={false} axisLine={false} />
                    <Tooltip cursor={{ fill: colors.rule, opacity: 0.4 }} />
                    <ChartLegend iconSize={10} wrapperStyle={{ fontSize: 12 }} />
                    <Bar dataKey="booked" name="booked" stackId="a" fill={colors.llm} />
                    <Bar dataKey="transferred" name="transferred" stackId="a" fill={colors.tts} />
                    <Bar dataKey="other" name="other" stackId="a" fill={colors.stt} radius={[2, 2, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </PanelBox>
            <PanelBox title="Where turns spend time, median">
              <div style={{ display: "grid", gap: 10 }}>
                {stages.map(([label, v]) => (
                  <div className="hbar" key={label}>
                    <span>{label}</span>
                    <div className="track"><span style={{ width: `${((v ?? 0) / maxStage) * 100}%` }} /></div>
                    <span className="fig">{v == null ? "n/a" : Math.round(v)}</span>
                  </div>
                ))}
              </div>
              <p className="hint">Milliseconds, median over agent turns. P50 to first audio {fmtMs(t.p50_first_audio_ms)}; {fmtInt(t.interruptions)} barge-ins.</p>
            </PanelBox>
          </div>
          <div className="halves">
            <PanelBox title="Outcomes" bodyless>
              <div className="tablewrap">
                <table className="t">
                  <thead><tr><th>Outcome</th><th className="fig">Calls</th><th className="fig">Share</th></tr></thead>
                  <tbody>
                    {d.outcomes.map((o) => (
                      <tr key={o.outcome}><td>{outcomeLabel(o.outcome)}</td><td className="fig">{o.count}</td><td className="fig">{fmtPct(outcomeTotal ? o.count / outcomeTotal : null)}</td></tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </PanelBox>
            <PanelBox title="Tools" bodyless>
              <div className="tablewrap">
                <table className="t">
                  <thead><tr><th>Tool</th><th className="fig">Runs</th><th className="fig">OK</th><th className="fig">Median</th></tr></thead>
                  <tbody>
                    {d.tools.map((x) => (
                      <tr key={x.tool}><td className="mono small">{x.tool}</td><td className="fig">{x.runs}</td><td className="fig">{fmtPct(x.ok_rate, 1)}</td><td className="fig">{fmtMs(x.p50_ms)}</td></tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </PanelBox>
          </div>
          <PanelBox title="Calls by hour of day">
            <div className="chart" role="img" aria-label="Calls by hour of day">
              <ResponsiveContainer>
                <BarChart data={d.hours} margin={{ top: 8, right: 8, bottom: 0, left: -20 }}>
                  <CartesianGrid vertical={false} stroke={colors.rule} />
                  <XAxis dataKey="hour" tick={{ fontSize: 11, fill: colors.muted }} tickLine={false} axisLine={{ stroke: colors.rule }} />
                  <YAxis allowDecimals={false} tick={{ fontSize: 11, fill: colors.muted }} tickLine={false} axisLine={false} />
                  <Tooltip cursor={{ fill: colors.rule, opacity: 0.4 }} />
                  <Bar dataKey="calls" fill={colors.llm} radius={[2, 2, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
            <p className="hint">Hours and days in the organisation’s time zone.</p>
          </PanelBox>
        </>
      )}
    </>
  );
}
