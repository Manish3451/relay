// Every call the agents will place: one-off, recurring rules, campaigns, callbacks, reminders, follow-ups.
// The scheduler (a cron every minute in production) claims due rows, runs the compliance guard, and dials.
import { useMemo, useState } from "react";
import { Link } from "react-router";

import { agentsApi } from "../../api/agents";
import { rulesApi, scheduleApi, type CallRuleInput } from "../../api/outbound";
import type { CallRule, ComplianceCheck, ScheduledCall, ScheduleStatus } from "../../api/types";
import { ContactPicker } from "../../components/ContactPicker";
import { Dialog, useConfirm, useToast } from "../../components/feedback";
import { AttemptTag, ScheduleTag } from "../../components/status";
import { Async, Empty, FormError, Groove, HeadRow, PanelBox, SelectField, Stats, Switch, Tag, TextField } from "../../components/ui";
import { addDays, browserTimeZone, fmtPhone, fmtWhen, fromLocalInput, isoDate, startOfWeek, TIME_ZONES, titleCase, toLocalInput } from "../../lib/format";
import { useOrg } from "../../lib/org";
import { useApi, useMutation, usePolling } from "../../lib/useApi";

const SOURCE: Record<ScheduledCall["source"], string> = {
  one_off: "one-off",
  rule: "recurring rule",
  campaign: "campaign",
  callback: "callback asked on a call",
  reminder: "reminder",
  follow_up: "auto follow-up",
};
const EV: Partial<Record<ScheduleStatus, string>> = { done: "done", calling: "calling", retrying: "retry", blocked: "blocked", no_answer: "noans", busy: "noans", failed: "blocked" };

export function Scheduled() {
  const [view, setView] = useState<"week" | "queue">("week");
  const [weekStart, setWeekStart] = useState(() => startOfWeek(new Date()));
  const [status, setStatus] = useState("");
  const [creating, setCreating] = useState(false);
  const [attemptsFor, setAttemptsFor] = useState<ScheduledCall | null>(null);
  const { can } = useOrg();
  const toast = useToast();
  const confirm = useConfirm();
  const weekEnd = addDays(weekStart, 7);

  const calls = useApi(
    () => scheduleApi.list(view === "week" ? { from: weekStart.toISOString(), to: weekEnd.toISOString(), limit: 500 } : { status, limit: 200 }),
    [view, weekStart.getTime(), status],
  );
  usePolling(calls.refetch, 15_000);

  const counts = useMemo(() => {
    const items = calls.data?.items ?? [];
    const n = (s: ScheduleStatus[]) => items.filter((c) => s.includes(c.status)).length;
    return { scheduled: n(["scheduled"]), calling: n(["calling"]), done: n(["done"]), retrying: n(["retrying", "no_answer", "busy"]), blocked: n(["blocked"]) };
  }, [calls.data]);

  const cancel = async (c: ScheduledCall) => {
    if (!(await confirm({ title: `Cancel the call to ${c.contact_name || fmtPhone(c.contact_phone)}?`, confirmLabel: "Cancel call", danger: true }))) return;
    try {
      await scheduleApi.cancel(c.id);
      void calls.refetch();
    } catch (e) {
      toast(e instanceof Error ? e.message : "Could not cancel", "bad");
    }
  };

  const tick = useMutation(scheduleApi.tick);
  const runTick = async () => {
    const r = await tick.run();
    if (r) {
      toast(`Scheduler ran: ${r.dialled} dialled, ${r.blocked} blocked, ${r.retried} retried, ${r.expired_rings} unanswered`);
      void calls.refetch();
    }
  };

  return (
    <>
      <HeadRow
        title="Scheduled calls"
        sub={`One-off, recurring, campaign and callback calls. Times shown in your browser’s zone (${browserTimeZone()}); each call rings inside the contact’s own calling hours.`}
        actions={
          <>
            <Groove label="View" value={view} onChange={setView} options={[["week", "Week"], ["queue", "Queue"]]} />
            {can("admin") ? <button type="button" className="btn btn--card" disabled={tick.busy} onClick={() => void runTick()}>{tick.busy ? "Running…" : "Run scheduler now"}</button> : null}
            {can("member") ? <button type="button" className="btn btn--ink" onClick={() => setCreating(true)}>Schedule a call</button> : null}
          </>
        }
      />
      <FormError error={tick.error} />
      <Stats items={[["Scheduled", counts.scheduled], ["Calling now", counts.calling], ["Done", counts.done], ["No answer, retrying", counts.retrying], ["Blocked by guard", counts.blocked]]} />

      {view === "week" ? (
        <>
          <div className="filters">
            <button type="button" className="btn btn--card btn--sm" onClick={() => setWeekStart(addDays(weekStart, -7))}>Previous week</button>
            <button type="button" className="btn btn--card btn--sm" onClick={() => setWeekStart(startOfWeek(new Date()))}>This week</button>
            <button type="button" className="btn btn--card btn--sm" onClick={() => setWeekStart(addDays(weekStart, 7))}>Next week</button>
            <span className="small muted">{weekStart.toLocaleDateString("en-GB", { day: "numeric", month: "short" })} to {addDays(weekStart, 6).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" })}</span>
          </div>
          <Async state={calls}>{(d) => <Week start={weekStart} items={d.items} onPick={setAttemptsFor} />}</Async>
        </>
      ) : (
        <>
          <div className="filters">
            <SelectField label="Status" value={status} onChange={(e) => setStatus(e.target.value)}>
              <option value="">Any status</option>
              {(["scheduled", "calling", "retrying", "no_answer", "busy", "done", "blocked", "failed", "cancelled"] as ScheduleStatus[]).map((s) => <option key={s} value={s}>{titleCase(s)}</option>)}
            </SelectField>
          </div>
          <Async state={calls} empty={(d) => (d.items.length ? null : <Empty title="Nothing in the queue">Schedule a call, start a campaign, or let an agent take a “call me back” request.</Empty>)}>
            {(d) => (
              <div className="panelbox">
                <div className="tablewrap">
                  <table className="t">
                    <thead><tr><th>Due</th><th>Contact</th><th>Why</th><th>Source</th><th className="fig">Try</th><th>Status</th><th /></tr></thead>
                    <tbody>
                      {d.items.map((c) => (
                        <tr key={c.id}>
                          <td>{fmtWhen(c.due_at)}{c.contact_time_zone ? <span className="sub">{fmtWhen(c.due_at, c.contact_time_zone)} {c.contact_time_zone}</span> : null}</td>
                          <td><Link to={`/app/contacts?id=${c.contact_id}`}>{c.contact_name || fmtPhone(c.contact_phone)}</Link><span className="sub">{c.agent_name}</span></td>
                          <td>{c.purpose || <span className="muted">no purpose given</span>}</td>
                          <td>{SOURCE[c.source]}</td>
                          <td className="fig">{c.attempts} of {c.max_attempts}</td>
                          <td><ScheduleTag status={c.status} reason={c.last_reason} /></td>
                          <td className="rowacts">
                            <button type="button" className="btn btn--card btn--sm" onClick={() => setAttemptsFor(c)}>Tries</button>
                            {can("member") && ["scheduled", "retrying"].includes(c.status) ? <button type="button" className="btn btn--danger btn--sm" onClick={() => void cancel(c)}>Cancel</button> : null}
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
      )}

      <Rules />

      {creating ? <ScheduleDialog onClose={() => setCreating(false)} onDone={() => { setCreating(false); void calls.refetch(); }} /> : null}
      {attemptsFor ? <AttemptsDialog call={attemptsFor} onClose={() => setAttemptsFor(null)} onChanged={() => void calls.refetch()} /> : null}
    </>
  );
}

function Week({ start, items, onPick }: { start: Date; items: ScheduledCall[]; onPick: (c: ScheduledCall) => void }) {
  const days = Array.from({ length: 7 }, (_, i) => addDays(start, i));
  const hours = [...new Set(items.map((c) => new Date(c.due_at).getHours()))].sort((a, b) => a - b);
  const today = isoDate(new Date());
  if (!items.length) return <Empty title="Nothing scheduled this week">Calls appear here at the hour they are due.</Empty>;
  return (
    <div className="cal cal--7" role="table" aria-label="Scheduled calls this week">
      <div className="h" />
      {days.map((d) => (
        <div key={d.toISOString()} className={`h${isoDate(d) === today ? " today" : ""}`}>
          {d.toLocaleDateString("en-GB", { weekday: "short", day: "numeric" })}
        </div>
      ))}
      {hours.map((h) => (
        <Row key={h} h={h} days={days} items={items} onPick={onPick} />
      ))}
    </div>
  );
}

function Row({ h, days, items, onPick }: { h: number; days: Date[]; items: ScheduledCall[]; onPick: (c: ScheduledCall) => void }) {
  return (
    <>
      <div className="tm">{String(h).padStart(2, "0")}:00</div>
      {days.map((d) => {
        const here = items.filter((c) => {
          const t = new Date(c.due_at);
          return isoDate(t) === isoDate(d) && t.getHours() === h;
        });
        return (
          <div key={d.toISOString()}>
            {here.map((c) => (
              <a key={c.id} href={`#sc-${c.id}`} className={`ev ${EV[c.status] ?? ""}`} onClick={(e) => { e.preventDefault(); onPick(c); }}
                title={`${c.purpose} (${titleCase(c.status)})`}>
                {c.contact_name || fmtPhone(c.contact_phone)}
                {c.status === "blocked" && c.last_reason ? `, ${c.last_reason}` : c.status !== "scheduled" ? `, ${titleCase(c.status)}` : ""}
              </a>
            ))}
          </div>
        );
      })}
    </>
  );
}

function ScheduleDialog({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const agents = useApi(() => agentsApi.list(), []);
  const [agentId, setAgentId] = useState("");
  const [contactId, setContactId] = useState("");
  const [due, setDue] = useState(() => toLocalInput(new Date(Date.now() + 3600_000).toISOString()));
  const [purpose, setPurpose] = useState("");
  const [tries, setTries] = useState(3);
  const [nextAllowed, setNextAllowed] = useState(true);
  const [check, setCheck] = useState<ComplianceCheck | null>(null);
  const agent = agentId || agents.data?.[0]?.id || "";

  const create = useMutation(() => scheduleApi.create({ agent_id: agent, contact_id: contactId, due_at: fromLocalInput(due), purpose, max_attempts: tries, next_allowed: nextAllowed }));
  const callNow = useMutation(() => scheduleApi.callNow({ agent_id: agent, contact_id: contactId, purpose }));
  const runCheck = async (id: string, at: string) => {
    if (!id) return setCheck(null);
    try {
      setCheck(await scheduleApi.compliance(id, fromLocalInput(at)));
    } catch {
      setCheck(null);
    }
  };
  const err = create.error ?? callNow.error;

  return (
    <Dialog wide title="Schedule a call" onClose={onClose}>
      <div style={{ display: "grid", gap: "var(--space-md)" }}>
        <SelectField label="Agent" value={agent} onChange={(e) => setAgentId(e.target.value)} error={err?.fields.agent_id}>
          {(agents.data ?? []).map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
        </SelectField>
        <ContactPicker value={contactId} onChange={(id) => { setContactId(id); void runCheck(id, due); }} error={err?.fields.contact_id} />
        <div className="formgrid">
          <TextField label="When (your time)" type="datetime-local" value={due} onChange={(e) => { setDue(e.target.value); void runCheck(contactId, e.target.value); }} error={err?.fields.due_at} />
          <SelectField label="Tries" value={String(tries)} onChange={(e) => setTries(Number(e.target.value))}>
            {[1, 2, 3, 4, 5].map((n) => <option key={n}>{n}</option>)}
          </SelectField>
          <TextField className="wide" label="Purpose (the agent is told this)" value={purpose} onChange={(e) => setPurpose(e.target.value)} placeholder="Confirm Thursday's visit" />
        </div>
        <label className="checks"><input type="checkbox" checked={nextAllowed} onChange={(e) => setNextAllowed(e.target.checked)} /> If that time is outside the contact’s calling hours, move it to the next allowed time</label>
        {check ? (
          <div className={check.allowed ? "notice" : "notice notice--warn"} role="status">
            {check.allowed ? "Compliance guard: allowed at that time." : `Compliance guard: ${check.reasons.map((r) => titleCase(r)).join(", ")}.`}
            {check.next_allowed_at && !check.allowed ? ` Next allowed: ${fmtWhen(check.next_allowed_at)}.` : ""}
          </div>
        ) : null}
        <FormError error={err} />
        <div className="dialog-acts">
          <button type="button" className="btn btn--card" onClick={onClose}>Cancel</button>
          <button type="button" className="btn btn--card" disabled={!contactId || !agent || callNow.busy} onClick={async () => { if (await callNow.run()) onDone(); }}>Call now</button>
          <button type="button" className="btn btn--ink" disabled={!contactId || !agent || create.busy} onClick={async () => { if (await create.run()) onDone(); }}>{create.busy ? "Scheduling…" : "Schedule"}</button>
        </div>
      </div>
    </Dialog>
  );
}

function AttemptsDialog({ call, onClose, onChanged }: { call: ScheduledCall; onClose: () => void; onChanged: () => void }) {
  const attempts = useApi(() => scheduleApi.attempts(call.id), [call.id]);
  const { can } = useOrg();
  const [due, setDue] = useState(toLocalInput(call.due_at));
  const move = useMutation(() => scheduleApi.reschedule(call.id, fromLocalInput(due)));
  return (
    <Dialog wide title={`${call.contact_name || fmtPhone(call.contact_phone)}: ${call.purpose || SOURCE[call.source]}`} onClose={onClose}>
      <p className="small muted">{call.agent_name}, {SOURCE[call.source]}, due {fmtWhen(call.due_at)}. <ScheduleTag status={call.status} reason={call.last_reason} /></p>
      {can("member") && ["scheduled", "retrying"].includes(call.status) ? (
        <div className="filters">
          <TextField label="Move to" type="datetime-local" value={due} onChange={(e) => setDue(e.target.value)} error={move.error?.fields.due_at} />
          <button type="button" className="btn btn--card btn--sm" disabled={move.busy} onClick={async () => { if (await move.run()) { onChanged(); onClose(); } }}>Move</button>
        </div>
      ) : null}
      <FormError error={move.error} />
      <Async state={attempts} empty={(l) => (l.length ? null : <p className="small muted">Not dialled yet.</p>)}>
        {(list) => (
          <div className="tablewrap">
            <table className="t">
              <thead><tr><th className="fig">Try</th><th>Started</th><th>Result</th><th>Reason</th><th /></tr></thead>
              <tbody>
                {list.map((a) => (
                  <tr key={a.id}>
                    <td className="fig">{a.attempt_no}</td>
                    <td>{fmtWhen(a.started_at)}</td>
                    <td><AttemptTag result={a.result} /></td>
                    <td>{a.reason ?? ""}</td>
                    <td>{a.call_id ? <Link to={`/app/calls/${a.call_id}`}>Call</Link> : null}</td>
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

function Rules() {
  const rules = useApi(() => rulesApi.list(), []);
  const { can } = useOrg();
  const toast = useToast();
  const confirm = useConfirm();
  const [editing, setEditing] = useState<CallRule | "new" | null>(null);
  const toggle = async (r: CallRule, active: boolean) => {
    try {
      const u = await rulesApi.update(r.id, { active });
      rules.setData((d) => (d ?? []).map((x) => (x.id === r.id ? u : x)));
    } catch (e) {
      toast(e instanceof Error ? e.message : "Could not save", "bad");
    }
  };
  const remove = async (r: CallRule) => {
    if (!(await confirm({ title: `Delete the rule “${r.name}”?`, body: "Calls it already scheduled stay in the queue.", confirmLabel: "Delete", danger: true }))) return;
    try {
      await rulesApi.remove(r.id);
      void rules.refetch();
    } catch (e) {
      toast(e instanceof Error ? e.message : "Could not delete", "bad");
    }
  };
  return (
    <PanelBox title="Recurring rules" right={can("member") ? <button type="button" className="btn btn--card btn--sm" onClick={() => setEditing("new")}>New rule</button> : undefined} bodyless>
      <Async state={rules} empty={(l) => (l.length ? null : <div className="body"><p className="small muted">No recurring rules. Example: every weekday at 10:00, call everyone booked for tomorrow.</p></div>)}>
        {(list) => (
          <div className="tablewrap">
            <table className="t">
              <thead><tr><th>Rule</th><th>Agent</th><th>Who</th><th>Next run</th><th>On</th><th /></tr></thead>
              <tbody>
                {list.map((r) => (
                  <tr key={r.id}>
                    <td>{r.name}<span className="sub mono">{r.rrule} ({r.time_zone})</span></td>
                    <td>{r.agent_name}</td>
                    <td>{r.audience.kind === "tomorrow_bookings" ? "Tomorrow’s bookings" : `${r.audience.contact_ids.length} contacts`}</td>
                    <td>{r.active ? fmtWhen(r.next_run_at) : <Tag tone="off">Paused</Tag>}</td>
                    <td><Switch checked={r.active} onChange={(on) => void toggle(r, on)} label={`${r.name} active`} disabled={!can("member")} /></td>
                    <td className="rowacts">
                      {can("member") ? (
                        <>
                          <button type="button" className="btn btn--card btn--sm" onClick={() => setEditing(r)}>Edit</button>
                          <button type="button" className="btn btn--danger btn--sm" onClick={() => void remove(r)}>Delete</button>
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
      {editing ? <RuleDialog rule={editing === "new" ? null : editing} onClose={() => setEditing(null)} onSaved={() => { setEditing(null); void rules.refetch(); }} /> : null}
    </PanelBox>
  );
}

const DAYS = [["MO", "Mon"], ["TU", "Tue"], ["WE", "Wed"], ["TH", "Thu"], ["FR", "Fri"], ["SA", "Sat"], ["SU", "Sun"]] as const;

/** Reads the simple weekly RRULEs this form writes; anything else is edited as raw text. */
function parseRrule(rrule: string): { days: string[]; time: string } | null {
  const m = /^FREQ=WEEKLY;BYDAY=([A-Z,]+);BYHOUR=(\d+);BYMINUTE=(\d+)$/.exec(rrule);
  if (!m) return null;
  return { days: (m[1] ?? "").split(","), time: `${(m[2] ?? "0").padStart(2, "0")}:${(m[3] ?? "0").padStart(2, "0")}` };
}

function RuleDialog({ rule, onClose, onSaved }: { rule: CallRule | null; onClose: () => void; onSaved: () => void }) {
  const agents = useApi(() => agentsApi.list(), []);
  const { org } = useOrg();
  const parsed = rule ? parseRrule(rule.rrule) : { days: ["MO", "TU", "WE", "TH", "FR"], time: "10:00" };
  const [raw, setRaw] = useState(rule && !parsed ? rule.rrule : "");
  const [days, setDays] = useState<string[]>(parsed?.days ?? []);
  const [time, setTime] = useState(parsed?.time ?? "10:00");
  const [name, setName] = useState(rule?.name ?? "Tomorrow’s reminders");
  const [purpose, setPurpose] = useState(rule?.purpose ?? "Remind them of tomorrow’s booking and confirm or move it");
  const [tz, setTz] = useState(rule?.time_zone ?? org?.time_zone ?? "UTC");
  const [agentId, setAgentId] = useState(rule?.agent_id ?? "");
  const [h, mi] = time.split(":");
  const rrule = raw || `FREQ=WEEKLY;BYDAY=${days.join(",")};BYHOUR=${Number(h)};BYMINUTE=${Number(mi)}`;
  const preview = useApi(() => rulesApi.preview(rrule, tz, 5), [rrule, tz], { enabled: !!rrule && (raw !== "" || days.length > 0) });
  const agent = agentId || agents.data?.[0]?.id || "";
  const body: CallRuleInput = { agent_id: agent, name, rrule, time_zone: tz, purpose, audience: rule?.audience ?? { kind: "tomorrow_bookings" }, active: rule?.active ?? true };
  const save = useMutation(() => (rule ? rulesApi.update(rule.id, body) : rulesApi.create(body)));

  return (
    <Dialog wide title={rule ? `Edit “${rule.name}”` : "New recurring rule"} onClose={onClose}>
      <div style={{ display: "grid", gap: "var(--space-md)" }}>
        <div className="formgrid">
          <TextField label="Name" value={name} onChange={(e) => setName(e.target.value)} error={save.error?.fields.name} />
          <SelectField label="Agent" value={agent} onChange={(e) => setAgentId(e.target.value)}>
            {(agents.data ?? []).map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
          </SelectField>
          <TextField className="wide" label="Purpose" value={purpose} onChange={(e) => setPurpose(e.target.value)} />
        </div>
        {!raw ? (
          <>
            <div className="checks" role="group" aria-label="Days">
              {DAYS.map(([code, label]) => (
                <label key={code}><input type="checkbox" checked={days.includes(code)} onChange={(e) => setDays(e.target.checked ? [...days, code] : days.filter((d) => d !== code))} /> {label}</label>
              ))}
            </div>
            <div className="formgrid">
              <TextField label="At" type="time" value={time} onChange={(e) => setTime(e.target.value)} />
              <SelectField label="In time zone" value={tz} onChange={(e) => setTz(e.target.value)}>
                {TIME_ZONES.map((z) => <option key={z}>{z}</option>)}
              </SelectField>
            </div>
          </>
        ) : (
          <TextField label="RRULE" value={raw} onChange={(e) => setRaw(e.target.value)} hint="RFC 5545, read in the time zone above." error={save.error?.fields.rrule} />
        )}
        <p className="hint">Calls go to everyone with a booking the next day. Each still passes the compliance guard.</p>
        {preview.data ? <div className="notice">Next runs: {preview.data.next.map((n) => fmtWhen(n)).join("; ") || "none"}</div> : null}
        {preview.error ? <p className="err">{preview.error.message}</p> : null}
        <FormError error={save.error} />
        <div className="dialog-acts">
          <button type="button" className="btn btn--card" onClick={onClose}>Cancel</button>
          <button type="button" className="btn btn--ink" disabled={save.busy || !agent || (!raw && !days.length)} onClick={async () => { if (await save.run()) onSaved(); }}>{save.busy ? "Saving…" : "Save rule"}</button>
        </div>
      </div>
    </Dialog>
  );
}
