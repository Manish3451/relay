// What check_availability may offer: business hours, services and who does them, slot rules, holidays,
// and the outbound calling hours. Whatever is set here, the database still refuses overlapping bookings.
import { useEffect, useState } from "react";

import { calendarApi } from "../../api/crm";
import { integrationsApi } from "../../api/platform";
import { WEEKDAYS, type BusinessHours, type CalendarSettings, type Resource, type Service, type Weekday } from "../../api/types";
import { Dialog, useConfirm, useToast } from "../../components/feedback";
import { Async, ErrorState, FormError, HeadRow, Loading, PanelBox, SelectField, Tag, TextField } from "../../components/ui";
import { fmtWhen, isoDate, TIME_ZONES, titleCase } from "../../lib/format";
import { useOrg } from "../../lib/org";
import { useApi, useMutation } from "../../lib/useApi";

export function Calendar() {
  const settings = useApi(() => calendarApi.settings(), []);
  if (settings.error && !settings.data) return <ErrorState error={settings.error} retry={() => void settings.refetch()} />;
  if (!settings.data) return <Loading />;
  return <Editor initial={settings.data} onSaved={(s) => settings.setData(s)} />;
}

function Editor({ initial, onSaved }: { initial: CalendarSettings; onSaved: (s: CalendarSettings) => void }) {
  const { can } = useOrg();
  const toast = useToast();
  const [s, setS] = useState(initial);
  const [holiday, setHoliday] = useState("");
  const set = (p: Partial<CalendarSettings>) => setS((x) => ({ ...x, ...p }));
  const editable = can("admin");
  const dirty = JSON.stringify(s) !== JSON.stringify(initial);
  const save = useMutation(() => {
    const { provider: _provider, ...body } = s;
    return calendarApi.saveSettings(body);
  });

  return (
    <>
      <HeadRow
        title="Calendar and availability"
        sub="What check_availability offers. The database refuses overlaps whatever is set here."
        actions={editable ? <button type="button" className="btn btn--ink" disabled={!dirty || save.busy} onClick={async () => { const r = await save.run(); if (r) { onSaved(r); toast("Calendar saved"); } }}>{save.busy ? "Saving…" : dirty ? "Save" : "Saved"}</button> : null}
      />
      <FormError error={save.error} />
      <div className="two">
        <div style={{ display: "grid", gap: "var(--space-lg)" }}>
          <PanelBox title="Business hours">
            <HoursEditor hours={s.business_hours} onChange={(h) => set({ business_hours: h })} disabled={!editable} />
            <div className="formgrid">
              <SelectField label="Time zone" value={s.time_zone} onChange={(e) => set({ time_zone: e.target.value })} disabled={!editable} error={save.error?.fields.time_zone}>
                {TIME_ZONES.map((z) => <option key={z}>{z}</option>)}
              </SelectField>
              <div className="field">
                <label htmlFor="hol">Add a holiday</label>
                <div style={{ display: "flex", gap: 8 }}>
                  <input id="hol" className="input" type="date" value={holiday} onChange={(e) => setHoliday(e.target.value)} disabled={!editable} />
                  <button type="button" className="btn btn--card btn--sm" disabled={!holiday || !editable} onClick={() => { set({ holidays: [...new Set([...s.holidays, holiday])].sort() }); setHoliday(""); }}>Add</button>
                </div>
              </div>
            </div>
            {s.holidays.length ? (
              <div className="toolpick" aria-label="Holidays">
                {s.holidays.map((h) => (
                  <button key={h} type="button" className="tag" aria-pressed="true" disabled={!editable} onClick={() => set({ holidays: s.holidays.filter((x) => x !== h) })} title="Remove">
                    {new Date(`${h}T12:00:00`).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" })} ×
                  </button>
                ))}
              </div>
            ) : <p className="hint">No holidays. Closed days and holidays are never offered, and outbound calls wait.</p>}
          </PanelBox>
          <Services />
          <Resources />
        </div>
        <div style={{ display: "grid", gap: "var(--space-lg)" }}>
          <PanelBox title="Slots">
            <div className="formgrid">
              <SelectField label="Slot start every" value={String(s.slot_minutes)} onChange={(e) => set({ slot_minutes: Number(e.target.value) })} disabled={!editable}>
                {[10, 15, 20, 30, 45, 60].map((m) => <option key={m} value={m}>{m} min</option>)}
              </SelectField>
              <SelectField label="Default buffer after" value={String(s.buffer_minutes)} onChange={(e) => set({ buffer_minutes: Number(e.target.value) })} disabled={!editable}>
                {[0, 5, 10, 15, 30, 45, 60].map((m) => <option key={m} value={m}>{m} min</option>)}
              </SelectField>
              <SelectField label="Earliest notice" value={String(s.min_notice_minutes)} onChange={(e) => set({ min_notice_minutes: Number(e.target.value) })} disabled={!editable}>
                {[0, 30, 60, 120, 240, 1440].map((m) => <option key={m} value={m}>{m < 60 ? `${m} min` : `${m / 60} h`}</option>)}
              </SelectField>
              <TextField label="Book up to (days ahead)" type="number" min={1} max={365} value={s.horizon_days} onChange={(e) => set({ horizon_days: Number(e.target.value) })} disabled={!editable} error={save.error?.fields.horizon_days} />
            </div>
          </PanelBox>
          <PanelBox title="Outbound calling hours">
            <p className="small muted">In each contact’s own time zone. The compliance guard holds every outbound call until it is inside these hours.</p>
            <div className="checks" role="group" aria-label="Calling days">
              {WEEKDAYS.map((d) => (
                <label key={d}><input type="checkbox" disabled={!editable} checked={s.calling_hours.days.includes(d)} onChange={(e) => set({ calling_hours: { ...s.calling_hours, days: e.target.checked ? [...s.calling_hours.days, d] : s.calling_hours.days.filter((x) => x !== d) } })} /> {titleCase(d)}</label>
              ))}
            </div>
            <div className="formgrid">
              <TextField label="From" type="time" value={s.calling_hours.start} onChange={(e) => set({ calling_hours: { ...s.calling_hours, start: e.target.value } })} disabled={!editable} />
              <TextField label="Until" type="time" value={s.calling_hours.end} onChange={(e) => set({ calling_hours: { ...s.calling_hours, end: e.target.value } })} disabled={!editable} />
            </div>
          </PanelBox>
          <Source provider={s.provider} />
          <Preview />
        </div>
      </div>
    </>
  );
}

function HoursEditor({ hours, onChange, disabled }: { hours: BusinessHours; onChange: (h: BusinessHours) => void; disabled: boolean }) {
  const setDay = (d: Weekday, ranges: [string, string][]) => onChange({ ...hours, [d]: ranges });
  return (
    <div style={{ display: "grid", gap: "var(--space-xs)" }}>
      {WEEKDAYS.map((d) => {
        const ranges = hours[d] ?? [];
        return (
          <div className="hours" key={d}>
            <b className="small">{titleCase(d)}</b>
            {ranges.length ? (
              <>
                <div style={{ display: "grid", gap: 4 }}>
                  {ranges.map(([a, b], i) => (
                    <div key={i} style={{ display: "flex", gap: 6, alignItems: "center" }}>
                      <input className="input" type="time" aria-label={`${d} opens`} value={a} disabled={disabled} onChange={(e) => setDay(d, ranges.map((r, j) => (j === i ? [e.target.value, r[1]] : r)))} />
                      <span className="muted small">to</span>
                      <input className="input" type="time" aria-label={`${d} closes`} value={b} disabled={disabled} onChange={(e) => setDay(d, ranges.map((r, j) => (j === i ? [r[0], e.target.value] : r)))} />
                      {ranges.length > 1 ? <button type="button" className="btn btn--card btn--sm" disabled={disabled} onClick={() => setDay(d, ranges.filter((_, j) => j !== i))} aria-label="Remove range">×</button> : null}
                    </div>
                  ))}
                </div>
                <button type="button" className="btn btn--card btn--sm" disabled={disabled} onClick={() => setDay(d, [...ranges, ["13:00", "17:00"]])} title="Add a second range, for example after lunch">Split</button>
                <button type="button" className="btn btn--card btn--sm" disabled={disabled} onClick={() => setDay(d, [])}>Close</button>
              </>
            ) : (
              <>
                <span className="muted small">closed</span>
                <span />
                <button type="button" className="btn btn--card btn--sm" disabled={disabled} onClick={() => setDay(d, [["09:00", "17:00"]])}>Open</button>
              </>
            )}
          </div>
        );
      })}
    </div>
  );
}

function Services() {
  const services = useApi(() => calendarApi.services(), []);
  const resources = useApi(() => calendarApi.resources(), []);
  const { can } = useOrg();
  const toast = useToast();
  const confirm = useConfirm();
  const [editing, setEditing] = useState<Service | "new" | null>(null);
  const who = (id: string) => {
    const rs = (resources.data ?? []).filter((r) => r.active && (!r.service_ids.length || r.service_ids.includes(id)));
    return rs.length ? rs.map((r) => r.name).join(", ") : "nobody";
  };
  const remove = async (s: Service) => {
    if (!(await confirm({ title: `Remove ${s.name}?`, body: "Existing bookings stay. Agents stop offering it.", confirmLabel: "Remove", danger: true }))) return;
    try { await calendarApi.removeService(s.id); void services.refetch(); } catch (e) { toast(e instanceof Error ? e.message : "Could not remove", "bad"); }
  };
  return (
    <PanelBox title="Services" right={can("admin") ? <button type="button" className="btn btn--card btn--sm" onClick={() => setEditing("new")}>Add service</button> : undefined} bodyless>
      <Async state={services} empty={(l) => (l.length ? null : <div className="body"><p className="small muted">No services. Add what callers can book.</p></div>)}>
        {(list) => (
          <div className="tablewrap">
            <table className="t">
              <thead><tr><th>Service</th><th className="fig">Length</th><th className="fig">Buffer after</th><th>Who can do it</th><th /></tr></thead>
              <tbody>
                {list.map((s) => (
                  <tr key={s.id}>
                    <td>{s.name} {s.active ? null : <Tag tone="off">Off</Tag>}</td>
                    <td className="fig">{s.duration_minutes} min</td>
                    <td className="fig">{s.buffer_minutes == null ? "default" : `${s.buffer_minutes} min`}</td>
                    <td>{who(s.id)}</td>
                    <td className="rowacts">{can("admin") ? <><button type="button" className="btn btn--card btn--sm" onClick={() => setEditing(s)}>Edit</button><button type="button" className="btn btn--danger btn--sm" onClick={() => void remove(s)}>Remove</button></> : null}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Async>
      {editing ? <ServiceDialog service={editing === "new" ? null : editing} onClose={() => setEditing(null)} onSaved={() => { setEditing(null); void services.refetch(); }} /> : null}
    </PanelBox>
  );
}

function ServiceDialog({ service, onClose, onSaved }: { service: Service | null; onClose: () => void; onSaved: () => void }) {
  const [name, setName] = useState(service?.name ?? "");
  const [duration, setDuration] = useState(service?.duration_minutes ?? 30);
  const [buffer, setBuffer] = useState<string>(service?.buffer_minutes == null ? "" : String(service.buffer_minutes));
  const [active, setActive] = useState(service?.active ?? true);
  const save = useMutation(() => {
    const body = { name, duration_minutes: duration, buffer_minutes: buffer === "" ? null : Number(buffer), active };
    return service ? calendarApi.updateService(service.id, body) : calendarApi.createService(body);
  });
  return (
    <Dialog title={service ? `Edit ${service.name}` : "Add service"} onClose={onClose}>
      <div className="formgrid">
        <TextField className="wide" label="Name" value={name} onChange={(e) => setName(e.target.value)} error={save.error?.fields.name} />
        <TextField label="Length (min)" type="number" min={5} max={720} step={5} value={duration} onChange={(e) => setDuration(Number(e.target.value))} error={save.error?.fields.duration_minutes} />
        <TextField label="Buffer after (min)" type="number" min={0} max={240} value={buffer} placeholder="calendar default" onChange={(e) => setBuffer(e.target.value)} />
      </div>
      <label className="checks"><input type="checkbox" checked={active} onChange={(e) => setActive(e.target.checked)} /> Offered to callers</label>
      <FormError error={save.error} />
      <div className="dialog-acts">
        <button type="button" className="btn btn--card" onClick={onClose}>Cancel</button>
        <button type="button" className="btn btn--ink" disabled={!name.trim() || save.busy} onClick={async () => { if (await save.run()) onSaved(); }}>Save</button>
      </div>
    </Dialog>
  );
}

function Resources() {
  const resources = useApi(() => calendarApi.resources(), []);
  const services = useApi(() => calendarApi.services(), []);
  const { can } = useOrg();
  const toast = useToast();
  const confirm = useConfirm();
  const [editing, setEditing] = useState<Resource | "new" | null>(null);
  const names = (ids: string[]) => (ids.length ? ids.map((id) => services.data?.find((s) => s.id === id)?.name ?? "removed").join(", ") : "every service");
  const remove = async (r: Resource) => {
    if (!(await confirm({ title: `Remove ${r.name}?`, body: "Existing bookings stay. No new ones are offered.", confirmLabel: "Remove", danger: true }))) return;
    try { await calendarApi.removeResource(r.id); void resources.refetch(); } catch (e) { toast(e instanceof Error ? e.message : "Could not remove", "bad"); }
  };
  return (
    <PanelBox title="People and rooms" right={can("admin") ? <button type="button" className="btn btn--card btn--sm" onClick={() => setEditing("new")}>Add</button> : undefined} bodyless>
      <Async state={resources} empty={(l) => (l.length ? null : <div className="body"><p className="small muted">Nobody to book. Add a person, chair or room.</p></div>)}>
        {(list) => (
          <div className="tablewrap">
            <table className="t">
              <thead><tr><th>Name</th><th>Kind</th><th>Does</th><th>Hours</th><th /></tr></thead>
              <tbody>
                {list.map((r) => (
                  <tr key={r.id}>
                    <td>{r.name} {r.active ? null : <Tag tone="off">Off</Tag>}</td>
                    <td>{titleCase(r.kind)}</td>
                    <td>{names(r.service_ids)}</td>
                    <td>{r.working_hours ? "own hours" : "business hours"}</td>
                    <td className="rowacts">{can("admin") ? <><button type="button" className="btn btn--card btn--sm" onClick={() => setEditing(r)}>Edit</button><button type="button" className="btn btn--danger btn--sm" onClick={() => void remove(r)}>Remove</button></> : null}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Async>
      {editing ? <ResourceDialog resource={editing === "new" ? null : editing} services={services.data ?? []} onClose={() => setEditing(null)} onSaved={() => { setEditing(null); void resources.refetch(); }} /> : null}
    </PanelBox>
  );
}

function ResourceDialog({ resource, services, onClose, onSaved }: { resource: Resource | null; services: Service[]; onClose: () => void; onSaved: () => void }) {
  const [name, setName] = useState(resource?.name ?? "");
  const [kind, setKind] = useState(resource?.kind ?? "person");
  const [ids, setIds] = useState<string[]>(resource?.service_ids ?? []);
  const [active, setActive] = useState(resource?.active ?? true);
  const save = useMutation(() => {
    const body = { name, kind, service_ids: ids, working_hours: resource?.working_hours ?? null, active };
    return resource ? calendarApi.updateResource(resource.id, body) : calendarApi.createResource(body);
  });
  return (
    <Dialog title={resource ? `Edit ${resource.name}` : "Add a person or room"} onClose={onClose}>
      <div className="formgrid">
        <TextField label="Name" value={name} onChange={(e) => setName(e.target.value)} error={save.error?.fields.name} />
        <SelectField label="Kind" value={kind} onChange={(e) => setKind(e.target.value)}>
          <option value="person">Person</option>
          <option value="room">Room</option>
          <option value="equipment">Equipment</option>
        </SelectField>
      </div>
      <span className="lbl">Services (none picked: every service)</span>
      <div className="checks">
        {services.map((s) => (
          <label key={s.id}><input type="checkbox" checked={ids.includes(s.id)} onChange={(e) => setIds(e.target.checked ? [...ids, s.id] : ids.filter((x) => x !== s.id))} /> {s.name}</label>
        ))}
      </div>
      <label className="checks"><input type="checkbox" checked={active} onChange={(e) => setActive(e.target.checked)} /> Can be booked</label>
      <FormError error={save.error} />
      <div className="dialog-acts">
        <button type="button" className="btn btn--card" onClick={onClose}>Cancel</button>
        <button type="button" className="btn btn--ink" disabled={!name.trim() || save.busy} onClick={async () => { if (await save.run()) onSaved(); }}>Save</button>
      </div>
    </Dialog>
  );
}

function Source({ provider }: { provider: CalendarSettings["provider"] }) {
  const integrations = useApi(() => integrationsApi.list(), []);
  const state = (kind: "google_calendar" | "calcom") => integrations.data?.find((i) => i.kind === kind);
  const row = (label: string, desc: string, on: boolean, configured: boolean) => (
    <div key={label}>
      <b className="small">{label}</b>
      <span className="muted small">{desc}</span>
      {on ? <Tag tone="ok">On</Tag> : <Tag tone="off">{configured ? "Off" : "Needs a key"}</Tag>}
    </div>
  );
  return (
    <PanelBox title="Calendar source">
      <div className="toollist">
        {row("Built-in", "Default. Bookings always land here first; the constraint is the referee.", provider === "builtin", true)}
        {row("Google Calendar", "Two-way sync. A failed push holds the booking and retries.", provider === "google", state("google_calendar")?.configured ?? false)}
        {row("Cal.com", "Use existing event types.", provider === "calcom", state("calcom")?.configured ?? false)}
      </div>
      <p className="hint">The source is set on the server (CALENDAR_PROVIDER). Keys stay in the server’s secrets.</p>
    </PanelBox>
  );
}

function Preview() {
  const services = useApi(() => calendarApi.services(), []);
  const [serviceId, setServiceId] = useState("");
  const [date, setDate] = useState(isoDate(new Date()));
  const service = serviceId || services.data?.find((s) => s.active)?.id || "";
  const slots = useApi(() => calendarApi.availability({ service_id: service, date, days: 1 }), [service, date], { enabled: !!service });
  useEffect(() => {
    if (!serviceId && service) setServiceId(service);
  }, [service, serviceId]);
  return (
    <PanelBox title="What a caller would be offered">
      <div className="formgrid">
        <SelectField label="Service" value={service} onChange={(e) => setServiceId(e.target.value)}>
          {(services.data ?? []).filter((s) => s.active).map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
        </SelectField>
        <TextField label="Day" type="date" value={date} onChange={(e) => setDate(e.target.value)} />
      </div>
      {slots.error ? <p className="err">{slots.error.message}</p> : null}
      {slots.data ? (
        slots.data.slots.length ? (
          <p className="small">{slots.data.slots.length} open slots: {slots.data.slots.slice(0, 12).map((s) => `${fmtWhen(s.starts_at).split(", ").at(-1)} ${s.resource_name}`).join("; ")}{slots.data.slots.length > 12 ? "…" : ""}</p>
        ) : <p className="small muted">Nothing open that day (closed, a holiday, fully booked or inside the notice period).</p>
      ) : null}
      <p className="hint">Uses the saved settings. Save first to preview changes.</p>
    </PanelBox>
  );
}
