// Everything outside Relay. A provider can only be switched on when its key is set in the server's secrets
// ("configured"); keys are never typed into or shown by the dashboard. Paid providers say so.
import { useState } from "react";
import { Link } from "react-router";

import { integrationsApi } from "../../api/platform";
import type { Integration } from "../../api/types";
import { Dialog, useToast } from "../../components/feedback";
import { Async, FormError, HeadRow, Switch, Tag, TextField } from "../../components/ui";
import { useOrg } from "../../lib/org";
import { useApi, useMutation } from "../../lib/useApi";

const GROUPS: [string, Integration["category"][]][] = [
  ["Calendar and CRM", ["calendar", "crm"]],
  ["Calls and messages", ["telephony", "messaging"]],
  ["Speech and the brain", ["speech", "llm"]],
  ["Webhooks", ["webhook"]],
];

export function Integrations() {
  const list = useApi(() => integrationsApi.list(), []);
  const [editing, setEditing] = useState<Integration | null>(null);
  return (
    <>
      <HeadRow title="Integrations" sub="Everything outside Relay. Each one stays off until the server has its key." />
      <Async state={list}>
        {(items) => (
          <>
            {GROUPS.map(([title, cats]) => {
              const here = items.filter((i) => cats.includes(i.category));
              if (!here.length) return null;
              return (
                <section key={title} style={{ display: "grid", gap: "var(--space-md)" }}>
                  <h2>{title}</h2>
                  <div className="thirds">
                    {here.map((i) => <Card key={i.kind} i={i} onEdit={() => setEditing(i)} />)}
                  </div>
                </section>
              );
            })}
          </>
        )}
      </Async>
      {editing ? <ConfigDialog i={editing} onClose={() => setEditing(null)} onSaved={(n) => { setEditing(null); list.setData((d) => (d ?? []).map((x) => (x.kind === n.kind ? n : x))); }} /> : null}
    </>
  );
}

function Card({ i, onEdit }: { i: Integration; onEdit: () => void }) {
  const { can } = useOrg();
  const tone = i.status === "connected" ? "ok" : i.status === "error" ? "bad" : "off";
  const label = i.status === "connected" ? "On" : i.status === "error" ? "Error" : i.configured ? "Off" : "No key";
  return (
    <div className="stock" style={{ padding: "var(--space-md)", display: "grid", gap: "var(--space-xs)", alignContent: "start" }}>
      <div style={{ display: "flex", justifyContent: "space-between", gap: 8 }}>
        <h3>{i.name}</h3>
        <Tag tone={tone}>{label}</Tag>
      </div>
      <p className="small muted">{i.description}{i.paid ? " Paid." : ""}</p>
      {i.last_error ? <p className="err">{i.last_error}</p> : null}
      {!i.configured ? <p className="hint">Set its key in the server’s secrets (see docs/DEPLOY.md), then switch it on here.</p> : null}
      {i.kind === "webhook" ? (
        <Link className="btn btn--card btn--sm" to="/app/settings?tab=webhooks" style={{ justifySelf: "start" }}>Manage webhooks</Link>
      ) : can("admin") ? (
        <button type="button" className="btn btn--card btn--sm" style={{ justifySelf: "start" }} onClick={onEdit}>Configure</button>
      ) : null}
    </div>
  );
}

function ConfigDialog({ i, onClose, onSaved }: { i: Integration; onClose: () => void; onSaved: (n: Integration) => void }) {
  const toast = useToast();
  const [enabled, setEnabled] = useState(i.enabled);
  const [rows, setRows] = useState<[string, string][]>(Object.entries(i.config).map(([k, v]) => [k, typeof v === "string" ? v : JSON.stringify(v)]));
  const save = useMutation(() => integrationsApi.save(i.kind, { enabled, config: Object.fromEntries(rows.filter(([k]) => k.trim())) }));
  const test = useMutation(() => integrationsApi.test(i.kind));
  return (
    <Dialog title={i.name} onClose={onClose}>
      <p className="small muted">{i.description}{i.paid ? " Using it costs money with that provider." : ""}</p>
      <div className="toollist">
        <div>
          <b className="small">Enabled</b>
          <span className="muted small">{i.configured ? "The server has its key." : "No key on the server: it cannot be switched on."}</span>
          <Switch checked={enabled} onChange={setEnabled} label={`${i.name} enabled`} disabled={!i.configured && !enabled} />
        </div>
      </div>
      <span className="lbl">Settings (not secrets)</span>
      {rows.map(([k, v], idx) => (
        <div className="formgrid" key={idx}>
          <TextField label="Name" value={k} onChange={(e) => setRows(rows.map((r, j) => (j === idx ? [e.target.value, r[1]] : r)))} />
          <TextField label="Value" value={v} onChange={(e) => setRows(rows.map((r, j) => (j === idx ? [r[0], e.target.value] : r)))} />
        </div>
      ))}
      <div><button type="button" className="btn btn--card btn--sm" onClick={() => setRows([...rows, ["", ""]])}>Add a setting</button></div>
      <FormError error={save.error ?? test.error} />
      <div className="dialog-acts">
        <button type="button" className="btn btn--card" disabled={test.busy} onClick={async () => { const r = await test.run(); if (r) toast(r.message, r.ok ? "ok" : "bad"); }}>{test.busy ? "Checking…" : "Check"}</button>
        <button type="button" className="btn btn--card" onClick={onClose}>Cancel</button>
        <button type="button" className="btn btn--ink" disabled={save.busy} onClick={async () => { const n = await save.run(); if (n) onSaved(n); }}>Save</button>
      </div>
    </Dialog>
  );
}
