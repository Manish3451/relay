// Which agent answers each number. Browser lines are free test numbers; a Twilio number (paid) can only be
// attached when the server has Twilio keys, and Relay never buys numbers itself.
import { useState } from "react";

import { agentsApi, numbersApi } from "../../api/agents";
import { integrationsApi } from "../../api/platform";
import type { PhoneNumber } from "../../api/types";
import { Dialog, useConfirm, useToast } from "../../components/feedback";
import { Async, Empty, FormError, HeadRow, SelectField, Tag, TextField } from "../../components/ui";
import { fmtPhone, fmtWhen } from "../../lib/format";
import { useOrg } from "../../lib/org";
import { useApi, useMutation } from "../../lib/useApi";

export function Numbers() {
  const numbers = useApi(() => numbersApi.list(), []);
  const agents = useApi(() => agentsApi.list(), []);
  const integrations = useApi(() => integrationsApi.list(), []);
  const { can } = useOrg();
  const toast = useToast();
  const confirm = useConfirm();
  const [adding, setAdding] = useState<"browser" | "twilio" | null>(null);
  const twilio = integrations.data?.find((i) => i.kind === "twilio")?.configured ?? false;

  const assign = async (n: PhoneNumber, agentId: string) => {
    try {
      const updated = await numbersApi.update(n.id, { agent_id: agentId || null });
      numbers.setData((d) => ({ items: (d?.items ?? []).map((x) => (x.id === n.id ? updated : x)) }));
      toast("Saved");
    } catch (e) {
      toast(e instanceof Error ? e.message : "Could not save", "bad");
    }
  };

  const release = async (n: PhoneNumber) => {
    if (!(await confirm({ title: `Remove ${fmtPhone(n.e164)}?`, body: "Calls to it will no longer reach an agent.", confirmLabel: "Remove", danger: true }))) return;
    try {
      await numbersApi.remove(n.id);
      void numbers.refetch();
    } catch (e) {
      toast(e instanceof Error ? e.message : "Could not remove", "bad");
    }
  };

  return (
    <>
      <HeadRow
        title="Phone numbers"
        sub="Which agent answers each number. Outbound calls show the agent's number."
        actions={can("admin") ? (
          <>
            <button type="button" className="btn btn--card" onClick={() => setAdding("browser")}>Add browser test line</button>
            <button type="button" className="btn btn--ink" aria-disabled={!twilio} title={twilio ? undefined : "Add Twilio keys on the server first"} onClick={() => twilio && setAdding("twilio")}>
              Attach a Twilio number
            </button>
          </>
        ) : null}
      />
      {!twilio ? <div className="notice notice--warn">Real phone numbers need Twilio keys on the server and cost money. Browser test lines are free.</div> : null}
      <Async state={numbers} empty={(d) => (d.items.length ? null : <Empty title="No numbers yet">Add a free browser test line so an agent can be called from the dashboard.</Empty>)}>
        {(d) => (
          <div className="panelbox">
            <div className="tablewrap">
              <table className="t">
                <thead><tr><th>Number</th><th>Label</th><th>Answers with</th><th>Provider</th><th>Added</th><th>Status</th><th /></tr></thead>
                <tbody>
                  {d.items.map((n) => (
                    <tr key={n.id}>
                      <td className="fig" style={{ textAlign: "left" }}>{fmtPhone(n.e164)}</td>
                      <td>{n.label || <span className="muted">none</span>}</td>
                      <td>
                        {can("admin") ? (
                          <>
                            <label className="visually-hidden" htmlFor={`ag-${n.id}`}>Agent for {n.e164}</label>
                            <select id={`ag-${n.id}`} className="input" value={n.agent_id ?? ""} onChange={(e) => void assign(n, e.target.value)}>
                              <option value="">No agent</option>
                              {(agents.data ?? []).map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
                            </select>
                          </>
                        ) : (n.agent_name ?? "none")}
                      </td>
                      <td>{n.provider === "browser" ? "Browser line, free" : "Twilio"}</td>
                      <td>{fmtWhen(n.created_at)}</td>
                      <td><Tag tone={n.status === "active" ? "ok" : "off"}>{n.status === "active" ? "Active" : "Released"}</Tag></td>
                      <td className="rowacts">{can("admin") ? <button type="button" className="btn btn--danger btn--sm" onClick={() => void release(n)}>Remove</button> : null}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </Async>
      {adding ? (
        <AddNumber provider={adding} agents={agents.data ?? []} onClose={() => setAdding(null)} onAdded={() => { setAdding(null); void numbers.refetch(); }} />
      ) : null}
    </>
  );
}

function AddNumber({ provider, agents, onClose, onAdded }: {
  provider: "browser" | "twilio";
  agents: { id: string; name: string }[];
  onClose: () => void;
  onAdded: () => void;
}) {
  const [label, setLabel] = useState("");
  const [agentId, setAgentId] = useState(agents[0]?.id ?? "");
  const [e164, setE164] = useState("");
  const add = useMutation(() =>
    numbersApi.create({ provider, label, agent_id: agentId || null, ...(provider === "twilio" ? { e164 } : {}) }));
  return (
    <Dialog title={provider === "browser" ? "Add a browser test line" : "Attach a Twilio number"} onClose={onClose}>
      {provider === "twilio" ? <p className="small muted">Enter a number your Twilio account already owns. Relay does not buy numbers.</p> : <p className="small muted">A free number that rings in the dashboard. Good for testing inbound calls.</p>}
      <div style={{ display: "grid", gap: "var(--space-md)" }}>
        {provider === "twilio" ? <TextField label="Twilio number" placeholder="+15550104400" value={e164} onChange={(e) => setE164(e.target.value)} error={add.error?.fields.e164} /> : null}
        <TextField label="Label" value={label} onChange={(e) => setLabel(e.target.value)} placeholder="Main line" />
        <SelectField label="Answers with" value={agentId} onChange={(e) => setAgentId(e.target.value)}>
          <option value="">No agent yet</option>
          {agents.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
        </SelectField>
        <FormError error={add.error} />
        <div className="dialog-acts">
          <button type="button" className="btn btn--card" onClick={onClose}>Cancel</button>
          <button type="button" className="btn btn--ink" disabled={add.busy} onClick={async () => { if (await add.run()) onAdded(); }}>{add.busy ? "Adding…" : "Add"}</button>
        </div>
      </div>
    </Dialog>
  );
}
