// Organisation, team and roles, API keys (shown once), webhooks with their deliveries, and the do-not-call list.
import { useState } from "react";
import { Link, useSearchParams } from "react-router";

import { accountApi } from "../../api/account";
import { dncApi } from "../../api/crm";
import { webhooksApi } from "../../api/platform";
import { WEBHOOK_EVENTS, type ApiKeyCreated, type Role, type Webhook, type WebhookCreated, type WebhookEvent } from "../../api/types";
import { Dialog, useConfirm, useToast } from "../../components/feedback";
import { Async, FormError, HeadRow, PanelBox, SelectField, Switch, Tag, TextField } from "../../components/ui";
import { fmtDate, fmtPhone, fmtWhen, TIME_ZONES, titleCase } from "../../lib/format";
import { useOrg } from "../../lib/org";
import { useApi, useMutation } from "../../lib/useApi";

type Tab = "org" | "team" | "keys" | "webhooks" | "compliance";
const TABS: [Tab, string][] = [["org", "Organisation"], ["team", "Team"], ["keys", "API keys"], ["webhooks", "Webhooks"], ["compliance", "Compliance"]];
const ROLES: Role[] = ["owner", "admin", "member", "viewer"];

export function Settings() {
  const [params, setParams] = useSearchParams();
  const tab = (params.get("tab") as Tab | null) ?? "org";
  const { org } = useOrg();
  return (
    <>
      <HeadRow title="Settings" sub={`Team, keys, webhooks and compliance for ${org?.name ?? "this organisation"}.`} />
      <nav className="tabs" aria-label="Settings sections">
        {TABS.map(([t, label]) => (
          <a key={t} href={`?tab=${t}`} aria-current={tab === t ? "page" : undefined} onClick={(e) => { e.preventDefault(); setParams({ tab: t }); }}>{label}</a>
        ))}
      </nav>
      {tab === "org" ? <OrgPanel /> : null}
      {tab === "team" ? <TeamPanel /> : null}
      {tab === "keys" ? <KeysPanel /> : null}
      {tab === "webhooks" ? <WebhooksPanel /> : null}
      {tab === "compliance" ? <CompliancePanel /> : null}
    </>
  );
}

function OrgPanel() {
  const { org, can, refresh } = useOrg();
  const toast = useToast();
  const [name, setName] = useState(org?.name ?? "");
  const [tz, setTz] = useState(org?.time_zone ?? "UTC");
  const save = useMutation(() => accountApi.updateOrg({ name, time_zone: tz }));
  return (
    <div className="halves">
      <PanelBox title="Organisation">
        <div className="formgrid">
          <TextField label="Name" value={name} onChange={(e) => setName(e.target.value)} disabled={!can("admin")} error={save.error?.fields.name} />
          <SelectField label="Time zone" value={tz} onChange={(e) => setTz(e.target.value)} disabled={!can("admin")}>
            {TIME_ZONES.map((z) => <option key={z}>{z}</option>)}
          </SelectField>
        </div>
        <p className="hint">Id <span className="mono">{org?.id}</span>, created {fmtDate(org?.created_at)}.</p>
        <FormError error={save.error} />
        {can("admin") ? <div><button type="button" className="btn btn--ink" disabled={save.busy} onClick={async () => { if (await save.run()) { toast("Saved"); await refresh(); } }}>Save</button></div> : null}
      </PanelBox>
      <PanelBox title="Where the data lives">
        <p className="small">Every row (calls, contacts, bookings, keys) carries this organisation’s id. Postgres row level security hides other organisations’ rows from every query, even if the API had a bug.</p>
      </PanelBox>
    </div>
  );
}

function TeamPanel() {
  const team = useApi(() => accountApi.team(), []);
  const { can, me } = useOrg();
  const toast = useToast();
  const confirm = useConfirm();
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<Role>("member");
  const invite = useMutation(() => accountApi.invite({ email, role }));
  const act = async (fn: () => Promise<unknown>, ok: string) => {
    try { await fn(); toast(ok); void team.refetch(); } catch (e) { toast(e instanceof Error ? e.message : "Could not do that", "bad"); }
  };
  return (
    <div className="two">
      <PanelBox title="Team" bodyless>
        <Async state={team}>
          {(t) => (
            <div className="tablewrap">
              <table className="t">
                <thead><tr><th>Person</th><th>Role</th><th>Since</th><th /></tr></thead>
                <tbody>
                  {t.members.map((m) => (
                    <tr key={m.user_id}>
                      <td>{m.name || m.email}<span className="sub">{m.email}</span></td>
                      <td>
                        {can("owner") && m.user_id !== me?.user.id ? (
                          <>
                            <label className="visually-hidden" htmlFor={`r-${m.user_id}`}>Role of {m.email}</label>
                            <select id={`r-${m.user_id}`} className="input" value={m.role} onChange={(e) => void act(() => accountApi.setRole(m.user_id, e.target.value as Role), "Role changed")}>
                              {ROLES.map((r) => <option key={r} value={r}>{titleCase(r)}</option>)}
                            </select>
                          </>
                        ) : titleCase(m.role)}
                      </td>
                      <td>{fmtDate(m.created_at)}</td>
                      <td className="rowacts">
                        {can("admin") && m.user_id !== me?.user.id && m.role !== "owner" ? (
                          <button type="button" className="btn btn--danger btn--sm" onClick={async () => { if (await confirm({ title: `Remove ${m.email}?`, confirmLabel: "Remove", danger: true })) void act(() => accountApi.removeMember(m.user_id), "Removed"); }}>Remove</button>
                        ) : null}
                      </td>
                    </tr>
                  ))}
                  {t.invites.map((i) => (
                    <tr key={i.id}>
                      <td>{i.email}<span className="sub">invited</span></td>
                      <td>{titleCase(i.role)}</td>
                      <td>{fmtDate(i.created_at)}</td>
                      <td className="rowacts">{can("admin") ? <button type="button" className="btn btn--card btn--sm" onClick={() => void act(() => accountApi.cancelInvite(i.id), "Invite cancelled")}>Cancel invite</button> : null}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Async>
      </PanelBox>
      {can("admin") ? (
        <PanelBox title="Invite someone">
          <TextField label="Email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} error={invite.error?.fields.email} />
          <SelectField label="Role" value={role} onChange={(e) => setRole(e.target.value as Role)} hint="Owner: everything. Admin: numbers, keys, team. Member: agents and calls. Viewer: read only.">
            {ROLES.filter((r) => r !== "owner").map((r) => <option key={r} value={r}>{titleCase(r)}</option>)}
          </SelectField>
          <FormError error={invite.error} />
          <div><button type="button" className="btn btn--ink" disabled={!email || invite.busy} onClick={async () => { if (await invite.run()) { setEmail(""); toast("Invited. They join when they first log in with that email."); void team.refetch(); } }}>Invite</button></div>
        </PanelBox>
      ) : null}
    </div>
  );
}

function KeysPanel() {
  const keys = useApi(() => accountApi.apiKeys(), []);
  const { can } = useOrg();
  const toast = useToast();
  const confirm = useConfirm();
  const [name, setName] = useState("");
  const [created, setCreated] = useState<ApiKeyCreated | null>(null);
  const create = useMutation(() => accountApi.createApiKey(name));
  return (
    <div className="two">
      <PanelBox title="API keys" bodyless>
        <Async state={keys} empty={(l) => (l.length ? null : <div className="body"><p className="small muted">No keys. A key lets your own systems call the Relay API as this organisation.</p></div>)}>
          {(list) => (
            <div className="tablewrap">
              <table className="t">
                <thead><tr><th>Name</th><th>Key</th><th>Created</th><th>Last used</th><th /></tr></thead>
                <tbody>
                  {list.map((k) => (
                    <tr key={k.id}>
                      <td>{k.name}</td>
                      <td className="mono small">{k.prefix}…</td>
                      <td>{fmtDate(k.created_at)}</td>
                      <td>{k.last_used_at ? fmtWhen(k.last_used_at) : "never"}</td>
                      <td className="rowacts">
                        {k.revoked_at ? <Tag tone="off">Revoked</Tag> : can("admin") ? (
                          <button type="button" className="btn btn--danger btn--sm" onClick={async () => {
                            if (!(await confirm({ title: `Revoke ${k.name}?`, body: "Anything using it stops working at once.", confirmLabel: "Revoke", danger: true }))) return;
                            try { await accountApi.revokeApiKey(k.id); void keys.refetch(); } catch (e) { toast(e instanceof Error ? e.message : "Could not revoke", "bad"); }
                          }}>Revoke</button>
                        ) : null}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Async>
      </PanelBox>
      {can("admin") ? (
        <PanelBox title="New key">
          <TextField label="Name" value={name} onChange={(e) => setName(e.target.value)} placeholder="Dispatch sync" error={create.error?.fields.name} />
          <FormError error={create.error} />
          <div><button type="button" className="btn btn--ink" disabled={!name.trim() || create.busy} onClick={async () => { const k = await create.run(); if (k) { setCreated(k); setName(""); void keys.refetch(); } }}>Create key</button></div>
          <p className="hint">Only a hash is stored. The key is shown once.</p>
        </PanelBox>
      ) : null}
      {created ? <ShowOnce title={`Key “${created.name}”`} secret={created.key} onClose={() => setCreated(null)} /> : null}
    </div>
  );
}

function ShowOnce({ title, secret, onClose }: { title: string; secret: string; onClose: () => void }) {
  const toast = useToast();
  return (
    <Dialog title={title} onClose={onClose}>
      <p className="small">Copy it now. It is not shown again.</p>
      <div className="secret">{secret}</div>
      <div className="dialog-acts">
        <button type="button" className="btn btn--card" onClick={async () => { await navigator.clipboard.writeText(secret); toast("Copied"); }}>Copy</button>
        <button type="button" className="btn btn--ink" onClick={onClose}>Done</button>
      </div>
    </Dialog>
  );
}

function WebhooksPanel() {
  const hooks = useApi(() => webhooksApi.list(), []);
  const { can } = useOrg();
  const toast = useToast();
  const confirm = useConfirm();
  const [url, setUrl] = useState("");
  const [events, setEvents] = useState<WebhookEvent[]>(["call.ended", "booking.created"]);
  const [created, setCreated] = useState<WebhookCreated | null>(null);
  const [open, setOpen] = useState<Webhook | null>(null);
  const create = useMutation(() => webhooksApi.create({ url, events }));
  const toggle = async (h: Webhook, active: boolean) => {
    try { const u = await webhooksApi.update(h.id, { active }); hooks.setData((d) => (d ?? []).map((x) => (x.id === h.id ? u : x))); } catch (e) { toast(e instanceof Error ? e.message : "Could not save", "bad"); }
  };
  return (
    <div className="two">
      <PanelBox title="Webhooks" bodyless>
        <Async state={hooks} empty={(l) => (l.length ? null : <div className="body"><p className="small muted">No webhooks. Add your system’s URL to hear about calls and bookings as they happen.</p></div>)}>
          {(list) => (
            <div className="tablewrap">
              <table className="t">
                <thead><tr><th>URL</th><th>Events</th><th>On</th><th /></tr></thead>
                <tbody>
                  {list.map((h) => (
                    <tr key={h.id}>
                      <td className="small" style={{ wordBreak: "break-all" }}>{h.url}<span className="sub mono">secret {h.signing_secret_preview}</span></td>
                      <td className="small">{h.events.join(", ")}</td>
                      <td><Switch checked={h.active} onChange={(on) => void toggle(h, on)} label={`${h.url} active`} disabled={!can("admin")} /></td>
                      <td className="rowacts">
                        <button type="button" className="btn btn--card btn--sm" onClick={() => setOpen(h)}>Deliveries</button>
                        {can("admin") ? (
                          <>
                            <button type="button" className="btn btn--card btn--sm" onClick={async () => { try { await webhooksApi.test(h.id); toast("Ping sent"); } catch (e) { toast(e instanceof Error ? e.message : "Could not send", "bad"); } }}>Send ping</button>
                            <button type="button" className="btn btn--danger btn--sm" onClick={async () => { if (!(await confirm({ title: "Delete this webhook?", confirmLabel: "Delete", danger: true }))) return; try { await webhooksApi.remove(h.id); void hooks.refetch(); } catch (e) { toast(e instanceof Error ? e.message : "Could not delete", "bad"); } }}>Delete</button>
                          </>
                        ) : null}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Async>
      </PanelBox>
      {can("admin") ? (
        <PanelBox title="Add a webhook">
          <TextField label="URL" type="url" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://your-system.example/relay" error={create.error?.fields.url} />
          <span className="lbl">Events</span>
          <div className="checks">
            {WEBHOOK_EVENTS.map((ev) => (
              <label key={ev}><input type="checkbox" checked={events.includes(ev)} onChange={(e) => setEvents(e.target.checked ? [...events, ev] : events.filter((x) => x !== ev))} /> <span className="mono small">{ev}</span></label>
            ))}
          </div>
          <FormError error={create.error} />
          <div><button type="button" className="btn btn--ink" disabled={!url || !events.length || create.busy} onClick={async () => { const h = await create.run(); if (h) { setCreated(h); setUrl(""); void hooks.refetch(); } }}>Add webhook</button></div>
          <p className="hint">Each request carries <span className="mono">X-Relay-Signature</span>: an HMAC-SHA256 of the timestamp and body with the signing secret. Failed deliveries are retried three times. <Link to="/docs#webhooks">Format</Link>.</p>
        </PanelBox>
      ) : null}
      {created ? <ShowOnce title="Signing secret" secret={created.signing_secret} onClose={() => setCreated(null)} /> : null}
      {open ? <Deliveries hook={open} onClose={() => setOpen(null)} /> : null}
    </div>
  );
}

function Deliveries({ hook, onClose }: { hook: Webhook; onClose: () => void }) {
  const list = useApi(() => webhooksApi.deliveries(hook.id), [hook.id]);
  return (
    <Dialog wide title={`Deliveries to ${hook.url}`} onClose={onClose}>
      <Async state={list} empty={(l) => (l.length ? null : <p className="small muted">Nothing sent yet.</p>)}>
        {(d) => (
          <div className="tablewrap">
            <table className="t">
              <thead><tr><th>Event</th><th>When</th><th className="fig">Tries</th><th className="fig">Last answer</th><th>Status</th></tr></thead>
              <tbody>
                {d.map((x) => (
                  <tr key={x.id}>
                    <td className="mono small">{x.event}</td>
                    <td>{fmtWhen(x.created_at)}</td>
                    <td className="fig">{x.attempts}</td>
                    <td className="fig">{x.last_status_code ?? "none"}</td>
                    <td><Tag tone={x.status === "delivered" ? "ok" : x.status === "failed" ? "bad" : "warn"}>{titleCase(x.status)}</Tag></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Async>
    </Dialog>
  );
}

function CompliancePanel() {
  const dnc = useApi(() => dncApi.list(), []);
  const { can } = useOrg();
  const toast = useToast();
  const [phone, setPhone] = useState("");
  const [reason, setReason] = useState("");
  const add = useMutation(() => dncApi.add(phone, reason));
  return (
    <div className="two">
      <PanelBox title="Do-not-call list" bodyless>
        <Async state={dnc} empty={(d) => (d.items.length ? null : <div className="body"><p className="small muted">Empty. Numbers on this list are never dialled, in any campaign or rule.</p></div>)}>
          {(d) => (
            <div className="tablewrap">
              <table className="t">
                <thead><tr><th>Number</th><th>Reason</th><th>Added</th><th /></tr></thead>
                <tbody>
                  {d.items.map((x) => (
                    <tr key={x.id}>
                      <td className="mono small">{fmtPhone(x.phone_e164)}</td>
                      <td>{x.reason || <span className="muted">none</span>}</td>
                      <td>{fmtDate(x.created_at)}</td>
                      <td className="rowacts">{can("member") ? <button type="button" className="btn btn--card btn--sm" onClick={async () => { try { await dncApi.remove(x.id); void dnc.refetch(); } catch (e) { toast(e instanceof Error ? e.message : "Could not remove", "bad"); } }}>Remove</button> : null}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Async>
      </PanelBox>
      <div style={{ display: "grid", gap: "var(--space-lg)" }}>
        {can("member") ? (
          <PanelBox title="Add a number">
            <TextField label="Phone" value={phone} onChange={(e) => setPhone(e.target.value)} error={add.error?.fields.phone} />
            <TextField label="Reason" value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Asked not to be called" />
            <FormError error={add.error} />
            <div><button type="button" className="btn btn--ink" disabled={!phone || add.busy} onClick={async () => { if (await add.run()) { setPhone(""); setReason(""); void dnc.refetch(); } }}>Add</button></div>
          </PanelBox>
        ) : null}
        <PanelBox title="Outbound rules, checked in code before every dial">
          <ul className="ticks">
            <li>The contact gave outbound consent (Contacts)</li>
            <li>The number is not on the do-not-call list</li>
            <li>Inside calling hours in the contact’s own time zone (<Link to="/app/calendar">Calendar</Link>), not on a holiday</li>
            <li>Every call opens with the AI disclosure line</li>
          </ul>
          <p className="hint">A call that fails a check is recorded as blocked, with its reason, and is never dialled.</p>
        </PanelBox>
      </div>
    </div>
  );
}
