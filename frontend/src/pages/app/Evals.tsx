// The scenario suite: scripted pretend callers against the real orchestrator and tool layer, on a scratch
// organisation. Every number here is from a SIMULATED run and is labelled so; scoring reads the database
// at the end of each scenario (was the right booking made?), not the agent's words.
import { useState } from "react";

import { evalsApi } from "../../api/platform";
import type { EvalResult, EvalRun } from "../../api/types";
import { Dialog } from "../../components/feedback";
import { Async, Empty, FormError, HeadRow, Loading, PanelBox, Stats, Tag } from "../../components/ui";
import { fmtPct, fmtWhen, titleCase } from "../../lib/format";
import { useOrg } from "../../lib/org";
import { useApi, useMutation, usePolling } from "../../lib/useApi";

export function Evals() {
  const runs = useApi(() => evalsApi.list(), []);
  const scenarios = useApi(() => evalsApi.scenarios(), []);
  const { can } = useOrg();
  const [picked, setPicked] = useState<string | null>(null);
  const [families, setFamilies] = useState<string[]>([]);
  const [choosing, setChoosing] = useState(false);
  const running = runs.data?.some((r) => r.status === "running") ?? false;
  usePolling(runs.refetch, 3000, running);
  const start = useMutation(() => evalsApi.run({ families: families.length ? families : undefined, brain: "rules" }));
  const current = runs.data?.find((r) => r.id === picked) ?? runs.data?.[0];

  return (
    <>
      <HeadRow
        title="Evaluations"
        sub="Simulated callers against your agents’ engine. Scored on the database at the end, not the words."
        actions={can("member") ? (
          <>
            <button type="button" className="btn btn--card" onClick={() => setChoosing(true)}>Scenarios{families.length ? ` (${families.length} families)` : ""}</button>
            <button type="button" className="btn btn--ink" disabled={start.busy || running} onClick={async () => { const r = await start.run(); if (r) { setPicked(r.id); void runs.refetch(); } }}>
              {running ? "Running…" : "Run suite"}
            </button>
          </>
        ) : null}
      />
      <div className="notice notice--warn">SIMULATED. Scripted callers and the offline rule brain, no real phone calls or speech. These numbers measure the flow, tools and database rules, not real-world accuracy.</div>
      <FormError error={start.error} />
      <Async state={runs} empty={(l) => (l.length ? null : (
        <Empty title="No runs yet">Run the suite: {scenarios.data ? `${scenarios.data.total} scenarios in ${scenarios.data.families.length} families` : "every scenario family"}, free and offline, about a minute.</Empty>
      ))}>
        {(list) => (
          <>
            {current ? <RunView run={current} /> : null}
            <PanelBox title="Runs" bodyless>
              <div className="tablewrap">
                <table className="t">
                  <thead><tr><th>Started</th><th>Brain</th><th className="fig">Scenarios</th><th className="fig">Passed</th><th>Status</th></tr></thead>
                  <tbody>
                    {list.map((r) => (
                      <tr key={r.id} className="go" onClick={() => setPicked(r.id)} aria-selected={current?.id === r.id}>
                        <td><a href={`#run-${r.id}`} onClick={(e) => { e.preventDefault(); setPicked(r.id); }}>{fmtWhen(r.started_at)}</a></td>
                        <td>{r.brain}</td>
                        <td className="fig">{r.scenario_count}</td>
                        <td className="fig">{r.passed_count}</td>
                        <td><Tag tone={r.status === "done" ? "ok" : r.status === "failed" ? "bad" : "live"}>{titleCase(r.status)}</Tag></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </PanelBox>
          </>
        )}
      </Async>
      {choosing ? (
        <Dialog title="Scenario families" onClose={() => setChoosing(false)}>
          <p className="small muted">Pick families to run, or none for the whole suite.</p>
          <Async state={scenarios}>
            {(s) => (
              <div className="toollist">
                {s.families.map((f) => (
                  <div key={f.family}>
                    <input type="checkbox" aria-label={f.family} checked={families.includes(f.family)} onChange={(e) => setFamilies(e.target.checked ? [...families, f.family] : families.filter((x) => x !== f.family))} />
                    <span className="small"><b>{titleCase(f.family)}</b> <span className="muted">{f.description}</span></span>
                    <span className="fig small">{f.count}</span>
                  </div>
                ))}
              </div>
            )}
          </Async>
          <div className="dialog-acts">
            <button type="button" className="btn btn--card" onClick={() => setFamilies([])}>All families</button>
            <button type="button" className="btn btn--ink" onClick={() => setChoosing(false)}>Done</button>
          </div>
        </Dialog>
      ) : null}
    </>
  );
}

function RunView({ run }: { run: EvalRun }) {
  const detail = useApi(() => evalsApi.get(run.id), [run.id, run.status, run.passed_count]);
  const [open, setOpen] = useState<EvalResult | null>(null);
  const m = run.metrics;
  if (run.status === "running") {
    return <div className="notice" role="status">Run started {fmtWhen(run.started_at)}: {run.scenario_count} scenarios, {run.passed_count} passed so far.</div>;
  }
  const byFamily = Object.entries(m.by_family ?? {});
  const failures = detail.data?.results.filter((r) => !r.passed) ?? [];
  return (
    <>
      <Stats items={[
        ["Scenarios (simulated)", run.scenario_count],
        ["Task completion", fmtPct(m.task_completion)],
        ["Booking accuracy", fmtPct(m.booking_accuracy)],
        ["Tool-call accuracy", fmtPct(m.tool_call_accuracy)],
        ["Transfer accuracy", fmtPct(m.transfer_accuracy)],
        ["Compliance blocks", fmtPct(m.compliance_blocks)],
        ["Callback accuracy", fmtPct(m.callback_accuracy)],
        ["Double bookings", m.double_bookings ?? "n/a"],
      ]} />
      <div className="two">
        <PanelBox title="By scenario family" right={<span className="small muted">{run.brain}, {fmtWhen(run.finished_at ?? run.started_at)}</span>} bodyless>
          <div className="tablewrap">
            <table className="t">
              <thead><tr><th>Family</th><th className="fig">Runs</th><th className="fig">Passed</th><th className="fig">Rate</th></tr></thead>
              <tbody>
                {byFamily.map(([f, v]) => (
                  <tr key={f}><td>{titleCase(f)}</td><td className="fig">{v.total}</td><td className="fig">{v.passed}</td><td className="fig">{fmtPct(v.total ? v.passed / v.total : null)}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
        </PanelBox>
        <PanelBox title="Failures to read" bodyless>
          {detail.loading && !detail.data ? <Loading /> : failures.length ? (
            <div className="tablewrap">
              <table className="t">
                <thead><tr><th>Scenario</th><th>What went wrong</th></tr></thead>
                <tbody>
                  {failures.map((r) => (
                    <tr key={r.scenario_id}>
                      <td><a href={`#s-${r.scenario_id}`} onClick={(e) => { e.preventDefault(); setOpen(r); }} className="mono small">{r.scenario_id}</a></td>
                      <td>{r.failure_reason ?? "failed"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : <div className="body"><p className="small muted">Every scenario in this run passed.</p></div>}
        </PanelBox>
      </div>
      {detail.data ? (
        <PanelBox title="Every scenario" bodyless>
          <div className="tablewrap">
            <table className="t">
              <thead><tr><th>Scenario</th><th>Family</th><th>Result</th></tr></thead>
              <tbody>
                {detail.data.results.map((r) => (
                  <tr key={r.scenario_id} className="go" onClick={() => setOpen(r)}>
                    <td className="mono small">{r.scenario_id}</td>
                    <td>{titleCase(r.family)}</td>
                    <td>{r.passed ? <Tag tone="ok">Passed</Tag> : <Tag tone="bad">Failed</Tag>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </PanelBox>
      ) : null}
      {open ? <ScenarioDialog runId={run.id} result={open} onClose={() => setOpen(null)} /> : null}
    </>
  );
}

function ScenarioDialog({ runId, result, onClose }: { runId: string; result: EvalResult; onClose: () => void }) {
  const detail = useApi(() => evalsApi.result(runId, result.scenario_id), [runId, result.scenario_id]);
  return (
    <Dialog wide title={`${result.scenario_id} (simulated)`} onClose={onClose}>
      <p className="small">{result.passed ? <Tag tone="ok">Passed</Tag> : <><Tag tone="bad">Failed</Tag> {result.failure_reason}</>}</p>
      <Async state={detail}>
        {(d) => (
          <>
            <div className="transcript">
              {d.transcript.map((l, i) => {
                const event = l.speaker === "tool" || l.speaker === "barge_in";
                return (
                  <div key={i} className={`line ${event ? "event" : l.speaker === "agent" ? "agent" : "caller"}`}>
                    <span className="ts">{l.state ? titleCase(l.state) : ""}</span>
                    <span className="who">{l.speaker === "barge_in" ? "Barge-in" : titleCase(l.speaker)}{l.caller && l.caller !== "a" ? ` ${l.caller}` : ""}</span>
                    <p>{l.speaker === "barge_in" ? `caller talked over the agent after: “${l.text}”` : l.text}</p>
                  </div>
                );
              })}
            </div>
            {Object.keys(d.metrics).length ? <pre className="json">{JSON.stringify(d.metrics, null, 2)}</pre> : null}
          </>
        )}
      </Async>
    </Dialog>
  );
}
