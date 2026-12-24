import { Link, useNavigate } from "react-router";

import { campaignsApi } from "../../api/outbound";
import { CampaignTag } from "../../components/status";
import { Async, Empty, HeadRow } from "../../components/ui";
import { fmtPct, windowText } from "../../lib/format";
import { useOrg } from "../../lib/org";
import { useApi } from "../../lib/useApi";

export function Campaigns() {
  const campaigns = useApi(() => campaignsApi.list(), []);
  const { can } = useOrg();
  const navigate = useNavigate();
  return (
    <>
      <HeadRow
        title="Campaigns"
        sub="Outbound calls to a list, inside a time window in each contact’s zone, with retries."
        actions={can("member") ? <Link className="btn btn--ink" to="/app/campaigns/new">New campaign</Link> : null}
      />
      <Async state={campaigns} empty={(l) => (l.length ? null : (
        <Empty title="No campaigns yet" action={can("member") ? <Link className="btn btn--card btn--sm" to="/app/campaigns/new">Create a campaign</Link> : null}>
          A campaign calls a list of contacts (or everyone with a tag) inside the hours you choose, and retries on no answer.
        </Empty>
      ))}>
        {(list) => (
          <div className="panelbox">
            <div className="tablewrap">
              <table className="t">
                <thead>
                  <tr><th>Campaign</th><th>Agent</th><th>Window</th><th className="fig">Contacts</th><th className="fig">Done</th><th className="fig">Answer rate</th><th className="fig">Blocked</th><th>Status</th></tr>
                </thead>
                <tbody>
                  {list.map((c) => (
                    <tr key={c.id} className="go" onClick={() => navigate(`/app/campaigns/${c.id}`)}>
                      <td><Link to={`/app/campaigns/${c.id}`} onClick={(e) => e.stopPropagation()}>{c.name}</Link><span className="sub">{c.purpose}</span></td>
                      <td>{c.agent_name}</td>
                      <td>{windowText(c.window)}</td>
                      <td className="fig">{c.counts.contacts}</td>
                      <td className="fig">{c.counts.done}</td>
                      <td className="fig">{fmtPct(c.answer_rate)}</td>
                      <td className="fig">{c.counts.blocked}</td>
                      <td><CampaignTag status={c.status} /></td>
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
