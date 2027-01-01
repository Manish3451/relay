// Top of the Live calls page: one row per agent with two ways to start a call.
//
//   Test this agent  → the full-screen browser call (free)
//   Call a number    → find or create the contact with that number, then POST /v1/calls/outbound
//                      (the compliance guard still runs: consent, DNC, calling hours), then run the scheduler once
//                      so it dials now. Browser telephony: it rings on the pretend phone here. Twilio: a real phone.
import { useState, type FormEvent } from "react";
import { Link } from "react-router";

import { agentsApi } from "../api/agents";
import { api } from "../api/client";
import { contactsApi } from "../api/crm";
import { scheduleApi } from "../api/outbound";
import type { AgentSummary, Contact, Health } from "../api/types";
import { fmtWhen } from "../lib/format";
import { useApi } from "../lib/useApi";
import { AgentStatusTag } from "./status";
import { useToast } from "./feedback";

export function AgentCallRows() {
  const agents = useApi(() => agentsApi.list(), []);
  const health = useApi(() => api.get<Health>("/api/health"), []);
  const [open, setOpen] = useState<string | null>(null);
  const realPhone = health.data?.providers.telephony === "twilio";
  const list = agents.data ?? [];
  if (!list.length) return null;

  return (
    <div className="panelbox agentcalls">
      <div className="tablewrap">
        <table className="t">
          <thead><tr><th>Agent</th><th>Status</th><th className="rowacts">Start a call</th></tr></thead>
          <tbody>
            {list.map((a) => (
              <AgentRow key={a.id} agent={a} open={open === a.id} realPhone={realPhone}
                onToggle={() => setOpen(open === a.id ? null : a.id)} />
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function AgentRow({ agent, open, realPhone, onToggle }: { agent: AgentSummary; open: boolean; realPhone: boolean; onToggle: () => void }) {
  return (
    <>
      <tr>
        <td><Link to={`/app/agents/${agent.id}`}>{agent.name}</Link></td>
        <td><AgentStatusTag status={agent.status} /></td>
        <td className="rowacts">
          <Link className="btn btn--ink btn--sm" to={`/app/agents/${agent.id}/call`}>Test this agent</Link>{" "}
          <button type="button" className="btn btn--card btn--sm" aria-expanded={open} onClick={onToggle}>Call a number</button>
        </td>
      </tr>
      {open ? (
        <tr className="agentcalls-form">
          <td colSpan={3}><CallNumberForm agent={agent} realPhone={realPhone} onDone={onToggle} /></td>
        </tr>
      ) : null}
    </>
  );
}

function CallNumberForm({ agent, realPhone, onDone }: { agent: AgentSummary; realPhone: boolean; onDone: () => void }) {
  const toast = useToast();
  const [phone, setPhone] = useState("");
  const [consent, setConsent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const findOrCreate = async (number: string): Promise<Contact> => {
    const digits = number.replace(/[^\d+]/g, "");
    const found = (await contactsApi.list({ q: digits, limit: 20 })).items.find((c) => c.phone_e164 === digits);
    if (found) {
      if (!found.consent_outbound && consent) return contactsApi.update(found.id, { consent_outbound: true });
      return found;
    }
    return contactsApi.create({ name: "", phone: digits, consent_outbound: consent });
  };

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!consent) return setError("Tick the box: an agent may only call people who agreed to it.");
    setBusy(true);
    try {
      const contact = await findOrCreate(phone.trim());
      const sc = await scheduleApi.callNow({ agent_id: agent.id, contact_id: contact.id, purpose: "Call from the Live calls page" });
      // the compliance guard moves a call made outside calling hours to the next allowed time: say so, don't pretend
      if (new Date(sc.due_at).getTime() - Date.now() > 2 * 60_000) {
        toast(`Outside calling hours for ${contact.phone_e164}. Scheduled for ${fmtWhen(sc.due_at)} (see Scheduled calls).`);
      } else {
        await scheduleApi.tick().catch(() => undefined); // admins dial at once; others wait for the next minute's run
        toast(realPhone ? `Calling ${contact.phone_e164}…` : `Calling ${contact.phone_e164}: it rings on the pretend phone here`);
      }
      onDone();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not start the call.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <form className="agentcalls-call" onSubmit={submit}>
      <label className="field">
        <span className="lbl">Phone number, with country code</span>
        <input className="input" type="tel" inputMode="tel" placeholder="+14155550123" value={phone} onChange={(e) => setPhone(e.target.value)} required autoFocus />
      </label>
      <label className="agentcalls-consent">
        <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
        <span>This person agreed to get a call from an automated agent</span>
      </label>
      <button type="submit" className="btn btn--ink btn--sm" disabled={busy || !phone.trim()}>{busy ? "Calling…" : `Call with ${agent.name}`}</button>
      <p className="hint">
        {realPhone
          ? "A real phone call through Twilio. Do-not-call and calling hours still apply."
          : "Phone lines aren't connected yet, so the call rings on the pretend phone on this page. Do-not-call and calling hours still apply."}
      </p>
      {error ? <p className="err" role="alert">{error}</p> : null}
    </form>
  );
}
