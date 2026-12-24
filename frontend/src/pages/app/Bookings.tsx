// Bookings made by agents and by people. The database refuses overlaps (an exclusion constraint), so a
// "slot_taken" answer here is the same rule that stops two callers getting one slot.
import { useState } from "react";
import { Link } from "react-router";

import { calendarApi, bookingsApi } from "../../api/crm";
import type { Booking, Slot } from "../../api/types";
import { ContactPicker } from "../../components/ContactPicker";
import { Dialog, useConfirm, useToast } from "../../components/feedback";
import { SyncTag } from "../../components/status";
import { Async, Empty, FormError, Groove, HeadRow, Loading, Pager, SelectField, Tag, TextField } from "../../components/ui";
import { addDays, fmtPhone, fmtWhen, isoDate, startOfWeek } from "../../lib/format";
import { useOrg } from "../../lib/org";
import { useApi, useMutation } from "../../lib/useApi";

export function Bookings() {
  const [view, setView] = useState<"week" | "list">("week");
  const [weekStart, setWeekStart] = useState(() => startOfWeek(new Date()));
  const [status, setStatus] = useState("confirmed");
  const [resource, setResource] = useState("");
  const [offset, setOffset] = useState(0);
  const [creating, setCreating] = useState(false);
  const [moving, setMoving] = useState<Booking | null>(null);
  const { can } = useOrg();
  const toast = useToast();
  const confirm = useConfirm();
  const resources = useApi(() => calendarApi.resources(), []);
  const range = view === "week" ? { from: weekStart.toISOString(), to: addDays(weekStart, 7).toISOString(), limit: 500 } : { limit: 50, offset };
  const bookings = useApi(() => bookingsApi.list({ ...range, status, resource_id: resource }), [view, weekStart.getTime(), status, resource, offset]);

  const cancel = async (b: Booking) => {
    if (!(await confirm({ title: `Cancel ${b.service_name} for ${b.contact_name}?`, body: `${fmtWhen(b.starts_at)} with ${b.resource_name}. The slot is freed at once.`, confirmLabel: "Cancel booking", danger: true }))) return;
    try {
      await bookingsApi.cancel(b.id);
      toast("Booking cancelled");
      void bookings.refetch();
    } catch (e) {
      toast(e instanceof Error ? e.message : "Could not cancel", "bad");
    }
  };

  return (
    <>
      <HeadRow
        title="Bookings"
        sub="Made by agents and people. Overlaps are refused by the database."
        actions={
          <>
            <Groove label="View" value={view} onChange={(v) => { setView(v); setOffset(0); }} options={[["week", "Week"], ["list", "List"]]} />
            {can("member") ? <button type="button" className="btn btn--ink" onClick={() => setCreating(true)}>New booking</button> : null}
          </>
        }
      />
      <div className="filters">
        {view === "week" ? (
          <>
            <button type="button" className="btn btn--card btn--sm" onClick={() => setWeekStart(addDays(weekStart, -7))}>Previous week</button>
            <button type="button" className="btn btn--card btn--sm" onClick={() => setWeekStart(startOfWeek(new Date()))}>This week</button>
            <button type="button" className="btn btn--card btn--sm" onClick={() => setWeekStart(addDays(weekStart, 7))}>Next week</button>
          </>
        ) : null}
        <SelectField label="Status" value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="confirmed">Confirmed</option>
          <option value="cancelled">Cancelled</option>
          <option value="">All</option>
        </SelectField>
        <SelectField label="With" value={resource} onChange={(e) => setResource(e.target.value)}>
          <option value="">Anyone</option>
          {(resources.data ?? []).map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
        </SelectField>
      </div>
      <Async state={bookings} empty={(d) => (d.items.length ? null : <Empty title={view === "week" ? "No bookings this week" : "No bookings"}>Agents book through check_availability and book_slot; you can book by hand with New booking.</Empty>)}>
        {(d) => (
          <>
            {view === "week" ? <Week start={weekStart} items={d.items} /> : null}
            <div className="panelbox">
              <div className="tablewrap">
                <table className="t">
                  <thead><tr><th>When</th><th>Service</th><th>Contact</th><th>With</th><th>Made by</th><th>Status</th><th /></tr></thead>
                  <tbody>
                    {d.items.map((b) => (
                      <tr key={b.id}>
                        <td>{fmtWhen(b.starts_at)}</td>
                        <td>{b.service_name}{b.notes ? <span className="sub">{b.notes}</span> : null}</td>
                        <td><Link to={`/app/contacts?id=${b.contact_id}`}>{b.contact_name || fmtPhone(b.contact_phone)}</Link></td>
                        <td>{b.resource_name}</td>
                        <td>{b.call_id ? <Link to={`/app/calls/${b.call_id}`}>An agent, on a call</Link> : "By hand"}</td>
                        <td>{b.status === "cancelled" ? <Tag tone="off">Cancelled</Tag> : <Tag tone="ok">Confirmed</Tag>} <SyncTag status={b.sync_status} /></td>
                        <td className="rowacts">
                          {can("member") && b.status === "confirmed" ? (
                            <>
                              <button type="button" className="btn btn--card btn--sm" onClick={() => setMoving(b)}>Move</button>
                              <button type="button" className="btn btn--danger btn--sm" onClick={() => void cancel(b)}>Cancel</button>
                            </>
                          ) : null}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {view === "list" ? <Pager total={d.total} limit={50} offset={offset} onChange={setOffset} /> : null}
            </div>
          </>
        )}
      </Async>
      {creating ? <BookDialog onClose={() => setCreating(false)} onDone={() => { setCreating(false); void bookings.refetch(); }} /> : null}
      {moving ? <BookDialog moving={moving} onClose={() => setMoving(null)} onDone={() => { setMoving(null); void bookings.refetch(); }} /> : null}
    </>
  );
}

function Week({ start, items }: { start: Date; items: Booking[] }) {
  const days = Array.from({ length: 7 }, (_, i) => addDays(start, i));
  const live = items.filter((b) => b.status === "confirmed");
  const hours = [...new Set(live.map((b) => new Date(b.starts_at).getHours()))].sort((a, b) => a - b);
  const today = isoDate(new Date());
  if (!hours.length) return null;
  return (
    <div className="cal cal--7" role="table" aria-label="Bookings this week">
      <div className="h" />
      {days.map((d) => <div key={d.toISOString()} className={`h${isoDate(d) === today ? " today" : ""}`}>{d.toLocaleDateString("en-GB", { weekday: "short", day: "numeric" })}</div>)}
      {hours.map((h) => (
        <WeekRow key={h} h={h} days={days} items={live} />
      ))}
    </div>
  );
}

function WeekRow({ h, days, items }: { h: number; days: Date[]; items: Booking[] }) {
  return (
    <>
      <div className="tm">{String(h).padStart(2, "0")}:00</div>
      {days.map((d) => (
        <div key={d.toISOString()}>
          {items.filter((b) => { const t = new Date(b.starts_at); return isoDate(t) === isoDate(d) && t.getHours() === h; }).map((b) => (
            <span key={b.id} className={`ev${b.call_id ? " done" : ""}`} title={`${b.service_name} with ${b.resource_name}`}>
              {new Date(b.starts_at).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" })} {b.service_name}, {b.contact_name}
            </span>
          ))}
        </div>
      ))}
    </>
  );
}

function BookDialog({ moving, onClose, onDone }: { moving?: Booking; onClose: () => void; onDone: () => void }) {
  const services = useApi(() => calendarApi.services(), []);
  const [serviceId, setServiceId] = useState(moving?.service_id ?? "");
  const [contactId, setContactId] = useState(moving?.contact_id ?? "");
  const [date, setDate] = useState(isoDate(new Date()));
  const [part, setPart] = useState("");
  const [slot, setSlot] = useState<Slot | null>(null);
  const [notes, setNotes] = useState("");
  const toast = useToast();
  const service = serviceId || services.data?.find((s) => s.active)?.id || "";
  const slots = useApi(() => calendarApi.availability({ service_id: service, date, days: 3, part_of_day: part || undefined }), [service, date, part], { enabled: !!service });
  const book = useMutation(() => (moving ? bookingsApi.move(moving.id, slot?.slot_id ?? "") : bookingsApi.create({ slot_id: slot?.slot_id ?? "", contact_id: contactId, notes })));

  const submit = async () => {
    if (await book.run()) {
      toast(moving ? "Booking moved" : "Booked");
      onDone();
    } else {
      void slots.refetch(); // a slot_taken answer means the list is stale
    }
  };

  return (
    <Dialog wide title={moving ? `Move ${moving.service_name} for ${moving.contact_name}` : "New booking"} onClose={onClose}>
      <div style={{ display: "grid", gap: "var(--space-md)" }}>
        {!moving ? <ContactPicker value={contactId} onChange={setContactId} error={book.error?.fields.contact_id} /> : null}
        <div className="formgrid">
          <SelectField label="Service" value={service} onChange={(e) => { setServiceId(e.target.value); setSlot(null); }} disabled={!!moving}>
            {(services.data ?? []).filter((s) => s.active).map((s) => <option key={s.id} value={s.id}>{s.name}, {s.duration_minutes} min</option>)}
          </SelectField>
          <TextField label="From day" type="date" value={date} onChange={(e) => { setDate(e.target.value); setSlot(null); }} />
          <SelectField label="Part of day" value={part} onChange={(e) => { setPart(e.target.value); setSlot(null); }}>
            <option value="">Any time</option>
            <option value="morning">Morning</option>
            <option value="afternoon">Afternoon</option>
            <option value="evening">Evening</option>
          </SelectField>
          {!moving ? <TextField label="Notes" value={notes} onChange={(e) => setNotes(e.target.value)} /> : null}
        </div>
        <div>
          <span className="lbl">Open slots (next 3 days)</span>
          {slots.loading && !slots.data ? <Loading /> : null}
          {slots.error ? <p className="err">{slots.error.message}</p> : null}
          {slots.data && !slots.data.slots.length ? <p className="small muted">No open slots then. Try another day.</p> : null}
          <div className="toolpick">
            {slots.data?.slots.map((s) => (
              <button key={s.slot_id} type="button" className="tag" aria-pressed={slot?.slot_id === s.slot_id} onClick={() => setSlot(s)}>
                {fmtWhen(s.starts_at)}, {s.resource_name}
              </button>
            ))}
          </div>
        </div>
        <FormError error={book.error} />
        <div className="dialog-acts">
          <button type="button" className="btn btn--card" onClick={onClose}>Cancel</button>
          <button type="button" className="btn btn--ink" disabled={!slot || (!moving && !contactId) || book.busy} onClick={() => void submit()}>
            {book.busy ? "Booking…" : moving ? "Move here" : "Book"}
          </button>
        </div>
      </div>
    </Dialog>
  );
}
