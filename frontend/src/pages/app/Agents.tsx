import { useEffect } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";

import { agentsApi } from "../../api/agents";
import { AgentStatusTag } from "../../components/status";
import { Async, Empty, HeadRow } from "../../components/ui";
import { fmtPhone, fmtWhen, titleCase } from "../../lib/format";
import { useOrg } from "../../lib/org";
import { useApi } from "../../lib/useApi";

export function Agents() {
  const agents = useApi(() => agentsApi.list(), []);
  const { can } = useOrg();
  const [params] = useSearchParams();
  const navigate = useNavigate();

  // the top bar's "Test call" lands here: open the first agent with its test call ready
  const first = agents.data?.[0];
  useEffect(() => {
    if (params.get("test") && first) navigate(`/app/agents/${first.id}/call`, { replace: true });
  }, [params, first, navigate]);

  return (
    <>
      <HeadRow
        title="Agents"
        sub="Each agent has a flow, tools, a voice and a version history."
        actions={can("member") ? <Link className="btn btn--ink" to="/app/onboarding">New agent</Link> : null}
      />
      <Async
        state={agents}
        empty={(list) =>
          list.length ? null : (
            <Empty title="No agents yet" action={<Link className="btn btn--card btn--sm" to="/app/onboarding">Create your first agent</Link>}>
              Start from a template; it takes about two minutes.
            </Empty>
          )
        }
      >
        {(list) => (
          <div className="panelbox">
            <div className="tablewrap">
              <table className="t">
                <thead>
                  <tr>
                    <th>Agent</th><th>Number</th><th>Version</th><th className="fig">Calls, 7 days</th><th className="fig">Booked, 7 days</th><th>Updated</th><th>Status</th><th><span className="sr-only">Actions</span></th>
                  </tr>
                </thead>
                <tbody>
                  {list.map((a) => (
                    <tr key={a.id}>
                      <td>
                        <Link to={`/app/agents/${a.id}`}>{a.name}</Link>
                        <span className="sub">{titleCase(a.template)} template</span>
                      </td>
                      <td>{a.number ? fmtPhone(a.number) : <span className="muted">none</span>}</td>
                      <td>
                        {a.published_version ? `v${a.published_version}` : "draft"}
                        {a.draft_changed && a.published_version ? <span className="sub">draft has changes</span> : null}
                      </td>
                      <td className="fig">{a.calls_7d}</td>
                      <td className="fig">{a.booked_7d}</td>
                      <td>{fmtWhen(a.updated_at)}</td>
                      <td><AgentStatusTag status={a.status} /></td>
                      <td className="rowactions">
                        <Link className="btn btn--card btn--sm" to={`/app/agents/${a.id}`} aria-label={`Edit ${a.name}`}>Edit</Link>
                        <Link className="btn btn--ink btn--sm" to={`/app/agents/${a.id}/call`} aria-label={`Test call ${a.name}`}>Test</Link>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </Async>
    </>
  );
}
