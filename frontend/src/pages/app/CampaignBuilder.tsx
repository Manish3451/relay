// Create or run a campaign: who to call, when (in each contact's own time zone), how often to retry.
// The compliance panel counts, from the real contact rows, who the guard will skip (do-not-call, no consent);
// the guard itself runs again at dial time, so nothing here can let a blocked call through.
import { useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";

import { agentsApi } from "../../api/agents";
import { contactsApi } from "../../api/crm";
import { campaignsApi } from "../../api/outbound";
import { WEEKDAYS, type CampaignInput, type CampaignSummary, type Weekday } from "../../api/types";
import { useConfirm, useToast } from "../../components/feedback";
import { AttemptTag, CampaignTag } from "../../components/status";
import { Async, ErrorState, FormError, HeadRow, Loading, Pager, PanelBox, SelectField, Stats, TextField } from "../../components/ui";
import { useCrumb } from "../../lib/crumb";
import { fmtPct, fmtPhone, fmtWhen, titleCase, windowText } from "../../lib/format";
import { useOrg } from "../../lib/org";
import { useApi, useMutation } from "../../lib/useApi";

const BACKOFFS: [string, number[]][] = [
  ["15 min, 1 h, next day", [15, 60, 1440]],
  ["2 h, then next day", [120, 1440]],
  ["1 h each time", [60, 60, 60]],
  ["Next day each time", [1440, 1440, 1440]],
];

export function CampaignBuilder() {
  const { id } = useParams();
  const existing = useApi(() => campaignsApi.get(id ?? ""), [id], { enabled: !!id });
  useCrumb(id ? existing.data?.name : "New campaign");
  if (id && existing.error && !existing.data) return <ErrorState error={existing.error} retry={() => void existing.refetch()} />;
  if (id && !existing.data) return <Loading />;
  return <Builder key={id ?? "new"} campaign={existing.data} reload={existing.refetch} />;
}

function Builder({ campaign, reload }: { campaign?: CampaignSummary; reload: () => Promise<void> }) {
  const navigate = useNavigate();
  const toast = useToast();
  const confirm = useConfirm();
  const { can } = useOrg();
  const agents = useApi(() => agentsApi.list(), []);
  const [name, setName] = useState(campaign?.name ?? "");
  const [agentId, setAgentId] = useState(campaign?.agent_id ?? "");
  const [purpose, setPurpose] = useState(campaign?.purpose ?? "");
  const [days, setDays] = useState<Weekday[]>(campaign?.window.days ?? ["tue", "wed", "thu"]);
  const [start, setStart] = useState(campaign?.window.start ?? "10:00");
  const [end, setEnd] = useState(campaign?.window.end ?? "17:00");
  const [tries, setTries] = useState(campaign?.max_attempts ?? 3);
  const [backoff, setBackoff] = useState<number[]>(campaign?.backoff_minutes ?? [15, 60, 1440]);
  const [startsOn, setStartsOn] = useState(campaign?.starts_on ?? "");
  const [endsOn, setEndsOn] = useState(campaign?.ends_on ?? "");
  const [tag, setTag] = useState("");
  const [picked, setPicked] = useState<string[]>([]);
  const editable = can("member") && (!campaign || campaign.status === "draft" || campaign.status === "paused");
  const agent = agentId || agents.data?.[0]?.id || "";

  const body: CampaignInput = {
    name, agent_id: agent, purpose, window: { days, start, end }, max_attempts: tries, backoff_minutes: backoff,
    starts_on: startsOn || null, ends_on: endsOn || null,
  };
  const save = useMutation(async () => {
    if (campaign) {
      await campaignsApi.update(campaign.id, body);
      if (picked.length || tag) await campaignsApi.addContacts(campaign.id, { contact_ids: picked.length ? picked : undefined, tag: tag || undefined });
      return campaign.id;
    }
    const c = await campaignsApi.create({ ...body, contact_ids: picked.length ? picked : undefined, tag: tag || undefined });
    return c.id;
  });
  const startIt = useMutation(() => campaignsApi.start(campaign?.id ?? ""));
  const pauseIt = useMutation(() => campaignsApi.pause(campaign?.id ?? ""));

  const onSave = async () => {
    const savedId = await save.run();
    if (!savedId) return;
    toast("Campaign saved");
    setPicked([]);
    setTag("");
    if (!campaign) navigate(`/app/campaigns/${savedId}`, { replace: true });
    else await reload();
  };

  const onStart = async () => {
    if (!campaign) return;
    if (!(await confirm({ title: `Start ${campaign.name}?`, body: `One call per contact is scheduled inside ${windowText(body.window)}, in each contact’s time zone. Blocked contacts are skipped with a reason.`, confirmLabel: "Start campaign" }))) return;
    if (await startIt.run()) { toast("Campaign started"); await reload(); }
  };

  const remove = async () => {
    if (!campaign || !(await confirm({ title: `Delete ${campaign.name}?`, body: "Calls not yet made are cancelled.", confirmLabel: "Delete", danger: true }))) return;
    try { await campaignsApi.remove(campaign.id); navigate("/app/campaigns"); } catch (e) { toast(e instanceof Error ? e.message : "Could not delete", "bad"); }
  };

  return (
    <>
      <HeadRow
        title={<>{campaign?.name || "New campaign"} {campaign ? <CampaignTag status={campaign.status} /> : null}</>}
        sub={campaign ? `${campaign.counts.contacts} contacts, ${campaign.counts.blocked} blocked by the compliance guard so far.` : "Choose who to call, when, and how often to retry."}
        actions={can("member") ? (
          <>
            {editable ? <button type="button" className="btn btn--card" disabled={save.busy || !name.trim() || !agent || !days.length} onClick={() => void onSave()}>{save.busy ? "Saving…" : campaign ? "Save" : "Save draft"}</button> : null}
            {campaign && (campaign.status === "draft" || campaign.status === "paused") ? <button type="button" className="btn btn--ink" disabled={startIt.busy || !campaign.counts.contacts} onClick={() => void onStart()}>{campaign.status === "paused" ? "Resume" : "Start campaign"}</button> : null}
            {campaign?.status === "running" ? <button type="button" className="btn btn--card" disabled={pauseIt.busy} onClick={async () => { if (await pauseIt.run()) await reload(); }}>Pause</button> : null}
          </>
        ) : null}
      />
      <FormError error={save.error ?? startIt.error ?? pauseIt.error} />
      {campaign ? (
        <Stats items={[["Contacts", campaign.counts.contacts], ["Pending", campaign.counts.pending], ["Scheduled", campaign.counts.scheduled], ["Done", campaign.counts.done], ["Failed", campaign.counts.failed], ["Blocked", campaign.counts.blocked], ["Answer rate", fmtPct(campaign.answer_rate)]]} />
      ) : null}
      <div className="two">
        <div style={{ display: "grid", gap: "var(--space-lg)" }}>
          <PanelBox title="What and who">
            <div className="formgrid">
              <TextField label="Name" value={name} onChange={(e) => setName(e.target.value)} disabled={!editable} error={save.error?.fields.name} />
              <SelectField label="Agent" value={agent} onChange={(e) => setAgentId(e.target.value)} disabled={!editable}>
                {(agents.data ?? []).map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
              </SelectField>
              <TextField className="wide" label="Goal (the agent is told this)" value={purpose} onChange={(e) => setPurpose(e.target.value)} disabled={!editable} placeholder="Book a spring tune-up visit, or record not interested" />
            </div>
          </PanelBox>
          {editable ? <ContactsPanel picked={picked} setPicked={setPicked} tag={tag} setTag={setTag} adding={!!campaign} /> : null}
          <PanelBox title="When">
            <div className="checks" role="group" aria-label="Days">
              {WEEKDAYS.map((d) => (
                <label key={d}><input type="checkbox" disabled={!editable} checked={days.includes(d)} onChange={(e) => setDays(e.target.checked ? [...days, d] : days.filter((x) => x !== d))} /> {titleCase(d)}</label>
              ))}
            </div>
            <div className="formgrid">
              <TextField label="From, contact’s local time" type="time" value={start} onChange={(e) => setStart(e.target.value)} disabled={!editable} error={save.error?.fields["window.start"]} />
              <TextField label="Until" type="time" value={end} onChange={(e) => setEnd(e.target.value)} disabled={!editable} error={save.error?.fields["window.end"]} />
              <TextField label="First day" type="date" value={startsOn} onChange={(e) => setStartsOn(e.target.value)} disabled={!editable} />
              <TextField label="Last day" type="date" value={endsOn} onChange={(e) => setEndsOn(e.target.value)} disabled={!editable} />
            </div>
            <p className="hint">The window is narrowed further by the organisation’s calling hours (Calendar settings). Calls never ring outside them.</p>
          </PanelBox>
          <PanelBox title="Retries">
            <div className="formgrid">
              <SelectField label="Tries per contact" value={String(tries)} onChange={(e) => setTries(Number(e.target.value))} disabled={!editable}>
                {[1, 2, 3, 4, 5].map((n) => <option key={n}>{n}</option>)}
              </SelectField>
              <SelectField label="Wait between tries" value={JSON.stringify(backoff)} onChange={(e) => setBackoff(JSON.parse(e.target.value) as number[])} disabled={!editable}>
                {BACKOFFS.map(([label, v]) => <option key={label} value={JSON.stringify(v)}>{label}</option>)}
                {!BACKOFFS.some(([, v]) => JSON.stringify(v) === JSON.stringify(backoff)) ? <option value={JSON.stringify(backoff)}>{backoff.join(", ")} min</option> : null}
              </SelectField>
            </div>
            <p className="hint">No answer or busy: tried again after the wait. Answered but goal missed: the agent’s follow-up setting applies.</p>
          </PanelBox>
        </div>
        <div style={{ display: "grid", gap: "var(--space-lg)" }}>
          <OpeningPreview agentId={agent} purpose={purpose} />
          {campaign ? <Attempts id={campaign.id} /> : null}
          {campaign && can("member") ? <div><button type="button" className="btn btn--danger btn--sm" onClick={() => void remove()}>Delete campaign</button></div> : null}
          {campaign ? null : <p className="small muted"><Link to="/app/contacts">Contacts</Link> need outbound consent and must not be on the do-not-call list to be called.</p>}
        </div>
      </div>
    </>
  );
}

function ContactsPanel({ picked, setPicked, tag, setTag, adding }: {
  picked: string[];
  setPicked: (ids: string[]) => void;
  tag: string;
  setTag: (t: string) => void;
  adding: boolean;
}) {
  const [q, setQ] = useState("");
  const [offset, setOffset] = useState(0);
  const contacts = useApi(() => contactsApi.list({ q, tag, limit: 50, offset }), [q, tag, offset]);
  const items = useMemo(() => contacts.data?.items ?? [], [contacts.data]);
  const chosen = items.filter((c) => picked.includes(c.id));
  const dnc = chosen.filter((c) => c.dnc).length;
  const noConsent = chosen.filter((c) => !c.dnc && !c.consent_outbound).length;

  return (
    <PanelBox title={adding ? "Add contacts" : "Contacts"}>
      <div className="formgrid">
        <TextField label="Everyone with the tag" value={tag} onChange={(e) => { setTag(e.target.value.trim()); setOffset(0); }} placeholder="boiler-2025" hint="Or pick people below." />
        <TextField label="Search" value={q} onChange={(e) => { setQ(e.target.value); setOffset(0); }} placeholder="Name or number" />
      </div>
      <Async state={contacts}>
        {(d) => (
          <>
            <div className="tablewrap">
              <table className="t">
                <thead><tr><th><span className="visually-hidden">Pick</span></th><th>Name</th><th>Phone</th><th>Consent</th></tr></thead>
                <tbody>
                  {d.items.map((c) => (
                    <tr key={c.id}>
                      <td><input type="checkbox" aria-label={`Pick ${c.name}`} checked={picked.includes(c.id)} onChange={(e) => setPicked(e.target.checked ? [...picked, c.id] : picked.filter((x) => x !== c.id))} /></td>
                      <td>{c.name || "No name"}</td>
                      <td>{fmtPhone(c.phone_e164)}</td>
                      <td>{c.dnc ? <span className="tag tag--bad">Do not call</span> : c.consent_outbound ? <span className="tag tag--ok">Yes</span> : <span className="tag">Unknown</span>}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Pager total={d.total} limit={50} offset={offset} onChange={setOffset} />
            <button type="button" className="btn btn--card btn--sm" style={{ justifySelf: "start" }} onClick={() => setPicked([...new Set([...picked, ...d.items.map((c) => c.id)])])}>Pick all on this page</button>
          </>
        )}
      </Async>
      <div className="notice">
        {tag ? `Every contact tagged “${tag}” (${contacts.data?.total ?? 0}). ` : ""}
        {picked.length} picked. The compliance guard will skip {dnc} on the do-not-call list and {noConsent} without outbound consent
        {picked.length > chosen.length ? " (counted for the contacts on this page)" : ""}.
      </div>
    </PanelBox>
  );
}

function OpeningPreview({ agentId, purpose }: { agentId: string; purpose: string }) {
  const agent = useApi(() => agentsApi.get(agentId), [agentId], { enabled: !!agentId });
  const who = agent.data?.draft.business_name || "this business";
  return (
    <PanelBox title="How each call opens">
      <div className="transcript">
        <div className="line agent"><span className="ts">0:00</span><span className="who">Agent</span><p>Hi, this is Relay, an automated assistant for {who}. This call may be recorded.</p></div>
        {purpose ? <div className="line event"><span className="ts" /><span className="who">Goal</span><p>{purpose}</p></div> : null}
      </div>
      <p className="hint">The disclosure line is added by the platform to every call and cannot be removed.</p>
    </PanelBox>
  );
}

function Attempts({ id }: { id: string }) {
  const [offset, setOffset] = useState(0);
  const attempts = useApi(() => campaignsApi.attempts(id, { limit: 25, offset }), [id, offset]);
  return (
    <PanelBox title="Call attempts" bodyless>
      <Async state={attempts} empty={(d) => (d.items.length ? null : <div className="body"><p className="small muted">No calls made yet.</p></div>)}>
        {(d) => (
          <>
            <div className="tablewrap">
              <table className="t">
                <thead><tr><th>Contact</th><th>When</th><th>Result</th></tr></thead>
                <tbody>
                  {d.items.map((a) => (
                    <tr key={a.id}>
                      <td>{a.call_id ? <Link to={`/app/calls/${a.call_id}`}>{a.contact_name || fmtPhone(a.contact_phone)}</Link> : (a.contact_name || fmtPhone(a.contact_phone))}<span className="sub">try {a.attempt_no}</span></td>
                      <td>{fmtWhen(a.started_at)}</td>
                      <td><AttemptTag result={a.result} />{a.reason ? <span className="sub">{a.reason}</span> : null}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Pager total={d.total} limit={25} offset={offset} onChange={setOffset} />
          </>
        )}
      </Async>
    </PanelBox>
  );
}
