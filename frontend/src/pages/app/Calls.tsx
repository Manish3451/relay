import { useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";

import { agentsApi } from "../../api/agents";
import { callsApi } from "../../api/calls";
import { OUTCOMES, type Direction } from "../../api/types";
import { OutcomeTag, outcomeLabel } from "../../components/status";
import { Async, Empty, Groove, HeadRow, Pager, SelectField, TextField } from "../../components/ui";
import { fmtDuration, fmtMs, fmtPhone, fmtWhen, titleCase } from "../../lib/format";
import { useApi } from "../../lib/useApi";

const LIMIT = 50;

export function Calls() {
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const direction = (params.get("direction") ?? "") as Direction | "";
  const outcome = params.get("outcome") ?? "";
  const agentId = params.get("agent_id") ?? "";
  const q = params.get("q") ?? "";
  const [offset, setOffset] = useState(0);
  const [search, setSearch] = useState(q);
  const agents = useApi(() => agentsApi.list(), []);
  const calls = useApi(
    () => callsApi.list({ direction, outcome, agent_id: agentId, q, limit: LIMIT, offset }),
    [direction, outcome, agentId, q, offset],
  );

  const set = (k: string, v: string) => {
    const next = new URLSearchParams(params);
    if (v) next.set(k, v);
    else next.delete(k);
    setParams(next);
    setOffset(0);
  };

  return (
    <>
      <HeadRow
        title="Calls"
        sub="Every call, inbound and outbound, with its outcome."
        actions={<Groove label="Direction" value={direction} onChange={(v) => set("direction", v)} options={[["", "All"], ["inbound", "Inbound"], ["outbound", "Outbound"]]} />}
      />
      <div className="filters">
        <form onSubmit={(e) => { e.preventDefault(); set("q", search.trim()); }}>
          <TextField label="Name or number" value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search, then Enter" />
        </form>
        <SelectField label="Outcome" value={outcome} onChange={(e) => set("outcome", e.target.value)}>
          <option value="">Any outcome</option>
          {OUTCOMES.map((o) => <option key={o} value={o}>{outcomeLabel(o)}</option>)}
        </SelectField>
        <SelectField label="Agent" value={agentId} onChange={(e) => set("agent_id", e.target.value)}>
          <option value="">All agents</option>
          {(agents.data ?? []).map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
        </SelectField>
      </div>
      <Async state={calls} empty={(d) => (d.items.length ? null : (
        <Empty title={q || outcome || direction || agentId ? "No calls match" : "No calls yet"} action={<Link className="btn btn--card btn--sm" to="/app/agents?test=1">Make a test call</Link>}>
          {q || outcome || direction || agentId ? "Try other filters." : "Every call, test calls included, is listed here with its transcript and trace."}
        </Empty>
      ))}>
        {(d) => (
          <div className="panelbox">
            <div className="tablewrap">
              <table className="t">
                <thead>
                  <tr><th>Call</th><th>Agent</th><th>Direction</th><th>Started</th><th className="fig">Length</th><th>Outcome</th><th className="fig">Tools</th><th className="fig">P95 turn</th></tr>
                </thead>
                <tbody>
                  {d.items.map((c) => {
                    const other = c.direction === "inbound" ? c.from_number : c.to_number;
                    return (
                      <tr key={c.id} className="go" onClick={() => navigate(`/app/calls/${c.id}`)}>
                        <td>
                          <Link to={`/app/calls/${c.id}`} onClick={(e) => e.stopPropagation()}>{c.contact_name || fmtPhone(other) || `Call ${c.number}`}</Link>
                          <span className="sub">{c.contact_name ? fmtPhone(other) : `Call ${c.number}`}{c.is_test ? ", test call" : ""}</span>
                        </td>
                        <td>{c.agent_name ?? <span className="muted">deleted agent</span>}</td>
                        <td>{titleCase(c.direction)}</td>
                        <td>{fmtWhen(c.started_at)}</td>
                        <td className="fig">{fmtDuration(c.duration_ms)}</td>
                        <td><OutcomeTag outcome={c.outcome} live={c.status === "live"} /></td>
                        <td className="fig">{c.tool_count}</td>
                        <td className="fig">{fmtMs(c.p95_first_audio_ms)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <Pager total={d.total} limit={LIMIT} offset={offset} onChange={setOffset} />
          </div>
        )}
      </Async>
    </>
  );
}
