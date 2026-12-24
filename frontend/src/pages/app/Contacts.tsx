// The built-in CRM. Consent and the do-not-call list are checked in code before every outbound call.
import { useState } from "react";
import { Link, useSearchParams } from "react-router";

import { contactsApi, dncApi } from "../../api/crm";
import type { Contact, ContactInput, ImportResult } from "../../api/types";
import { Dialog, useConfirm, useToast } from "../../components/feedback";
import { OutcomeTag } from "../../components/status";
import { Async, Empty, ErrorState, FormError, HeadRow, KV, Loading, Pager, PanelBox, SelectField, Switch, Tag, TextArea, TextField } from "../../components/ui";
import { fmtPhone, fmtWhen, TIME_ZONES } from "../../lib/format";
import { useOrg } from "../../lib/org";
import { useApi, useMutation } from "../../lib/useApi";

const LIMIT = 50;

export function Contacts() {
  const [params, setParams] = useSearchParams();
  const selected = params.get("id");
  const [q, setQ] = useState("");
  const [tag, setTag] = useState("");
  const [offset, setOffset] = useState(0);
  const [editing, setEditing] = useState<Contact | "new" | null>(null);
  const [importing, setImporting] = useState(false);
  const { can } = useOrg();
  const contacts = useApi(() => contactsApi.list({ q, tag, limit: LIMIT, offset }), [q, tag, offset]);
  const pick = (id: string | null) => {
    const next = new URLSearchParams(params);
    if (id) next.set("id", id);
    else next.delete("id");
    setParams(next);
  };

  return (
    <>
      <HeadRow
        title="Contacts"
        sub="The built-in CRM. Consent and do-not-call are checked before every outbound call."
        actions={can("member") ? (
          <>
            <button type="button" className="btn btn--card" onClick={() => setImporting(true)}>Import CSV</button>
            <button type="button" className="btn btn--ink" onClick={() => setEditing("new")}>New contact</button>
          </>
        ) : null}
      />
      <div className="filters">
        <TextField label="Search" value={q} onChange={(e) => { setQ(e.target.value); setOffset(0); }} placeholder="Name, phone or email" />
        <TextField label="Tag" value={tag} onChange={(e) => { setTag(e.target.value.trim()); setOffset(0); }} placeholder="any tag" />
      </div>
      <div className="two">
        <Async state={contacts} empty={(d) => (d.items.length ? null : (
          <Empty title={q || tag ? "No contacts match" : "No contacts yet"}>
            {q || tag ? "Try another search." : "Agents add callers here as they call. You can also import a CSV."}
          </Empty>
        ))}>
          {(d) => (
            <div className="panelbox">
              <div className="tablewrap">
                <table className="t">
                  <thead><tr><th>Name</th><th>Phone</th><th>Time zone</th><th>Outbound consent</th><th>Last call</th></tr></thead>
                  <tbody>
                    {d.items.map((c) => (
                      <tr key={c.id} className="go" onClick={() => pick(c.id)} aria-selected={selected === c.id}>
                        <td><a href={`?id=${c.id}`} onClick={(e) => { e.preventDefault(); pick(c.id); }}>{c.name || "No name"}</a>{c.tags.length ? <span className="sub">{c.tags.join(", ")}</span> : null}</td>
                        <td className="mono small">{fmtPhone(c.phone_e164)}</td>
                        <td>{c.time_zone ?? <span className="muted">organisation’s</span>}</td>
                        <td>{c.dnc ? <Tag tone="bad">Do not call</Tag> : c.consent_outbound ? <Tag tone="ok">Yes</Tag> : <Tag>Unknown</Tag>}</td>
                        <td>{c.last_called_at ? fmtWhen(c.last_called_at) : <span className="muted">never</span>}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <Pager total={d.total} limit={LIMIT} offset={offset} onChange={setOffset} />
            </div>
          )}
        </Async>
        {selected ? (
          <ContactPanel id={selected} onEdit={setEditing} onGone={() => { pick(null); void contacts.refetch(); }} onChanged={() => void contacts.refetch()} />
        ) : (
          <PanelBox title="A contact"><p className="small muted">Pick someone to see their calls, bookings and messages.</p></PanelBox>
        )}
      </div>
      {editing ? (
        <ContactDialog contact={editing === "new" ? null : editing} onClose={() => setEditing(null)}
          onSaved={(c) => { setEditing(null); pick(c.id); void contacts.refetch(); }} />
      ) : null}
      {importing ? <ImportDialog onClose={() => setImporting(false)} onDone={() => void contacts.refetch()} /> : null}
    </>
  );
}

function ContactPanel({ id, onEdit, onGone, onChanged }: { id: string; onEdit: (c: Contact) => void; onGone: () => void; onChanged: () => void }) {
  const contact = useApi(() => contactsApi.get(id), [id]);
  const activity = useApi(() => contactsApi.activity(id), [id]);
  const { can } = useOrg();
  const toast = useToast();
  const confirm = useConfirm();

  if (contact.error && !contact.data) return <ErrorState error={contact.error} retry={() => void contact.refetch()} />;
  const c = contact.data;
  if (!c) return <Loading />;

  const setDnc = async (on: boolean) => {
    try {
      if (on) await dncApi.add(c.phone_e164, "added from Contacts");
      else {
        const entry = (await dncApi.list()).items.find((d) => d.phone_e164 === c.phone_e164);
        if (entry) await dncApi.remove(entry.id);
      }
      await contact.refetch();
      onChanged();
      toast(on ? "Added to the do-not-call list" : "Removed from the do-not-call list");
    } catch (e) {
      toast(e instanceof Error ? e.message : "Could not change", "bad");
    }
  };
  const setConsent = async (on: boolean) => {
    try {
      contact.setData(await contactsApi.update(c.id, { consent_outbound: on }));
      onChanged();
    } catch (e) {
      toast(e instanceof Error ? e.message : "Could not change", "bad");
    }
  };
  const remove = async () => {
    if (!(await confirm({ title: `Delete ${c.name || fmtPhone(c.phone_e164)}?`, body: "Their scheduled calls are cancelled. Past calls stay in the log.", confirmLabel: "Delete contact", danger: true }))) return;
    try {
      await contactsApi.remove(c.id);
      onGone();
    } catch (e) {
      toast(e instanceof Error ? e.message : "Could not delete", "bad");
    }
  };

  const upcoming = activity.data?.bookings.filter((b) => b.status === "confirmed" && new Date(b.starts_at) > new Date()) ?? [];
  return (
    <PanelBox title={c.name || "No name"} right={can("member") ? <button type="button" className="btn btn--card btn--sm" onClick={() => onEdit(c)}>Edit</button> : undefined}>
      <KV rows={[
        ["Phone", <span className="fig" key="p">{fmtPhone(c.phone_e164)}</span>],
        ["Email", c.email ?? "none"],
        ["Time zone", c.time_zone ?? "the organisation’s"],
        ["Bookings", `${upcoming.length} upcoming`],
        ["Notes", c.notes || "none"],
      ]} />
      <div className="toollist">
        <div><b className="small">Outbound consent</b><span className="muted small">May the agents call this person?</span><Switch checked={c.consent_outbound} onChange={(on) => void setConsent(on)} label="Outbound consent" disabled={!can("member")} /></div>
        <div><b className="small">Do not call</b><span className="muted small">Never dialled, even inside a campaign</span><Switch checked={c.dnc} onChange={(on) => void setDnc(on)} label="Do not call" disabled={!can("member")} /></div>
      </div>
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        <Link className="btn btn--card btn--sm" to="/app/scheduled">Schedule a call</Link>
        {activity.data?.calls[0] ? <Link className="btn btn--card btn--sm" to={`/app/calls/${activity.data.calls[0].id}`}>Last call</Link> : null}
        {can("member") ? <button type="button" className="btn btn--danger btn--sm" onClick={() => void remove()}>Delete</button> : null}
      </div>
      <Async state={activity}>
        {(a) => (
          <>
            <h3>Calls</h3>
            {a.calls.length ? (
              <div className="toollist">
                {a.calls.slice(0, 8).map((call) => (
                  <div key={call.id}><Link className="small" to={`/app/calls/${call.id}`}>Call {call.number}</Link><span className="muted small">{fmtWhen(call.started_at)}, {call.direction}</span><OutcomeTag outcome={call.outcome} live={call.status === "live"} /></div>
                ))}
              </div>
            ) : <p className="small muted">No calls yet.</p>}
            <h3>Bookings</h3>
            {a.bookings.length ? (
              <div className="toollist">
                {a.bookings.slice(0, 8).map((b) => (
                  <div key={b.id}><span className="small">{b.service_name}</span><span className="muted small">{fmtWhen(b.starts_at)}, {b.resource_name}</span><Tag tone={b.status === "confirmed" ? "ok" : "off"}>{b.status}</Tag></div>
                ))}
              </div>
            ) : <p className="small muted">No bookings.</p>}
            <h3>Messages</h3>
            {a.messages.length ? (
              <div className="toollist">
                {a.messages.slice(0, 8).map((m) => (
                  <div key={m.id}><span className="small">{m.channel.toUpperCase()}</span><span className="muted small">{m.body}</span><Tag tone={m.status === "sent" ? "ok" : m.status === "failed" ? "bad" : "off"}>{m.status === "logged_not_sent" ? "Logged, not sent" : m.status}</Tag></div>
                ))}
              </div>
            ) : <p className="small muted">No messages.</p>}
          </>
        )}
      </Async>
    </PanelBox>
  );
}

function ContactDialog({ contact, onClose, onSaved }: { contact: Contact | null; onClose: () => void; onSaved: (c: Contact) => void }) {
  const [form, setForm] = useState<ContactInput>({
    name: contact?.name ?? "",
    phone: contact?.phone_e164 ?? "",
    email: contact?.email ?? "",
    time_zone: contact?.time_zone ?? "",
    consent_outbound: contact?.consent_outbound ?? false,
    tags: contact?.tags ?? [],
    notes: contact?.notes ?? "",
  });
  const [tags, setTags] = useState((contact?.tags ?? []).join(", "));
  const set = (p: Partial<ContactInput>) => setForm((f) => ({ ...f, ...p }));
  const save = useMutation(() => {
    const body = { ...form, email: form.email || null, time_zone: form.time_zone || null, tags: tags.split(",").map((t) => t.trim()).filter(Boolean) };
    return contact ? contactsApi.update(contact.id, body) : contactsApi.create(body);
  });
  const f = save.error?.fields ?? {};
  return (
    <Dialog wide title={contact ? `Edit ${contact.name || "contact"}` : "New contact"} onClose={onClose}>
      <form style={{ display: "grid", gap: "var(--space-md)" }} onSubmit={async (e) => { e.preventDefault(); const c = await save.run(); if (c) onSaved(c); }}>
        <div className="formgrid">
          <TextField label="Name" value={form.name} onChange={(e) => set({ name: e.target.value })} error={f.name} />
          <TextField label="Phone" value={form.phone} onChange={(e) => set({ phone: e.target.value })} required hint="Any format; saved as +1 555 014 2277 style." error={f.phone} />
          <TextField label="Email" type="email" value={form.email ?? ""} onChange={(e) => set({ email: e.target.value })} error={f.email} />
          <SelectField label="Time zone" value={form.time_zone ?? ""} onChange={(e) => set({ time_zone: e.target.value })} error={f.time_zone}>
            <option value="">The organisation’s</option>
            {TIME_ZONES.map((z) => <option key={z}>{z}</option>)}
          </SelectField>
          <TextField className="wide" label="Tags (comma separated)" value={tags} onChange={(e) => setTags(e.target.value)} />
          <TextArea className="wide" label="Notes" value={form.notes ?? ""} onChange={(e) => set({ notes: e.target.value })} rows={3} />
        </div>
        <label className="checks"><input type="checkbox" checked={!!form.consent_outbound} onChange={(e) => set({ consent_outbound: e.target.checked })} /> This person agreed to be called by an automated assistant</label>
        <FormError error={save.error} />
        <div className="dialog-acts">
          <button type="button" className="btn btn--card" onClick={onClose}>Cancel</button>
          <button type="submit" className="btn btn--ink" disabled={save.busy || !form.phone.trim()}>{save.busy ? "Saving…" : "Save"}</button>
        </div>
      </form>
    </Dialog>
  );
}

const CSV_EXAMPLE = "name,phone,email,time_zone,consent\nDana Whitfield,555 014 2277,dana@example.com,America/New_York,yes";

function ImportDialog({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const [csv, setCsv] = useState("");
  const [result, setResult] = useState<ImportResult | null>(null);
  const run = useMutation(contactsApi.importCsv);
  const readFile = async (file: File | undefined) => {
    if (file) setCsv(await file.text());
  };
  return (
    <Dialog wide title="Import contacts from CSV" onClose={onClose}>
      <p className="small muted">Columns: name, phone, email, time_zone, consent (yes/no). Phones are checked; a row with an incomplete number is skipped with its reason. An existing phone number is updated, not duplicated.</p>
      <div className="field">
        <label htmlFor="csvfile">CSV file</label>
        <input id="csvfile" type="file" accept=".csv,text/csv" onChange={(e) => void readFile(e.target.files?.[0])} />
      </div>
      <TextArea label="Or paste" rows={8} value={csv} onChange={(e) => setCsv(e.target.value)} placeholder={CSV_EXAMPLE} />
      <FormError error={run.error} />
      {result ? (
        <div className="notice" role="status">
          {result.created} created, {result.updated} updated, {result.skipped.length} skipped.
          {result.skipped.length ? (
            <ul className="small">{result.skipped.slice(0, 20).map((s) => <li key={s.row}>Row {s.row}: {s.reason}</li>)}</ul>
          ) : null}
        </div>
      ) : null}
      <div className="dialog-acts">
        <button type="button" className="btn btn--card" onClick={onClose}>{result ? "Close" : "Cancel"}</button>
        <button type="button" className="btn btn--ink" disabled={!csv.trim() || run.busy} onClick={async () => { const r = await run.run(csv); if (r) { setResult(r); onDone(); } }}>
          {run.busy ? "Importing…" : "Import"}
        </button>
      </div>
    </Dialog>
  );
}
