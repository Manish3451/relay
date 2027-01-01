// "What to capture": the fields the after-call step fills from the transcript (backend/app/postcall/extract.py).
//
//   [on] Capture the call as JSON                         [Use order preset]
//   ┌ customer_name   Text ▾   "The caller's name"            ↑ ↓ ✕ ┐
//   ├ items           List ▾   "Every product they ordered"   ↑ ↓ ✕ ┤
//   │   product  Text ▾  "The product, with size"   ✕                │
//   │   quantity Number ▾ "How many"                ✕                │
//   │   + Add a column                                               │
//   └ + Add a field                                                  ┘
//
// The rules match the server's (agent_spec.py): names are snake_case (we convert as you type), unique, at most
// 30 fields; a list needs at least one column. Errors show here before saving, so a save never bounces.
import { useState } from "react";

import { agentsApi } from "../api/agents";
import type { ExtractField, Extraction, FieldType, ItemField } from "../api/types";
import { useConfirm, useToast } from "./feedback";
import { PanelBox, Switch } from "./ui";

const TYPES: [FieldType, string][] = [
  ["text", "Text"], ["number", "Number"], ["date", "Date"], ["phone", "Phone"], ["yes_no", "Yes / no"], ["list", "List"],
];
const MAX_FIELDS = 30;
const MAX_COLS = 10;
const NAME = /^[a-z][a-z0-9_]{0,39}$/;

// "Customer Name!" → "customer_name": what the server accepts
export function toName(s: string): string {
  return s.toLowerCase().replace(/[\s-]+/g, "_").replace(/[^a-z0-9_]/g, "").replace(/^[^a-z]+/, "").slice(0, 40);
}

export function fieldErrors(x: Extraction): Record<string, string> {
  const out: Record<string, string> = {};
  const seen = new Set<string>();
  x.fields.forEach((f, i) => {
    if (!NAME.test(f.name)) out[`${i}`] = "Give it a name (letters, numbers, _).";
    else if (seen.has(f.name)) out[`${i}`] = "Two fields have this name.";
    seen.add(f.name);
    if (f.type === "list" && !f.item_fields.length) out[`${i}.cols`] = "A list needs at least one column.";
    const cols = new Set<string>();
    f.item_fields.forEach((c, j) => {
      if (!NAME.test(c.name)) out[`${i}.${j}`] = "Name this column.";
      else if (cols.has(c.name)) out[`${i}.${j}`] = "Two columns have this name.";
      cols.add(c.name);
    });
  });
  return out;
}

const blankField = (): ExtractField => ({ name: "", type: "text", description: "", item_fields: [] });
const blankCol = (): ItemField => ({ name: "", type: "text", description: "" });

export function ExtractionEditor({ value, onChange, editable }: {
  value: Extraction | undefined;
  onChange: (x: Extraction) => void;
  editable: boolean;
}) {
  const x: Extraction = value ?? { enabled: false, fields: [] };
  const errs = fieldErrors(x);
  const confirm = useConfirm();
  const toast = useToast();
  const [loading, setLoading] = useState(false);

  const setFields = (fields: ExtractField[]) => onChange({ ...x, fields });
  const update = (i: number, p: Partial<ExtractField>) => setFields(x.fields.map((f, k) => (k === i ? { ...f, ...p } : f)));
  const move = (i: number, d: -1 | 1) => {
    const next = [...x.fields];
    const [f] = next.splice(i, 1);
    next.splice(i + d, 0, f!);
    setFields(next);
  };
  const setType = (i: number, type: FieldType) =>
    update(i, { type, item_fields: type === "list" ? (x.fields[i]!.item_fields.length ? x.fields[i]!.item_fields : [blankCol()]) : [] });
  const setCols = (i: number, cols: ItemField[]) => update(i, { item_fields: cols });

  const preset = async () => {
    if (x.fields.length && !(await confirm({ title: "Replace your fields?", body: "The order preset replaces the fields you have now.", confirmLabel: "Use the preset" }))) return;
    setLoading(true);
    try {
      const order = (await agentsApi.templates()).find((t) => t.template === "order");
      if (!order) throw new Error("The order template is missing");
      onChange({ enabled: true, fields: order.spec.extraction.fields });
      toast("Order fields added: save the draft to keep them");
    } catch (e) {
      toast(e instanceof Error ? e.message : "Couldn't load the preset", "bad");
    } finally {
      setLoading(false);
    }
  };

  return (
    <PanelBox title="What to capture" right={editable ? (
      <button type="button" className="btn btn--card btn--sm" disabled={loading} onClick={() => void preset()}>{loading ? "Loading…" : "Use order preset"}</button>
    ) : null}>
      <div className="toollist">
        <div>
          <code>extract_json</code>
          <span className="muted small">after each call, fill these fields from what the caller said (one Claude Haiku request, well under a cent)</span>
          <Switch checked={x.enabled} onChange={(enabled) => onChange({ ...x, enabled })} label="Capture the call as JSON" disabled={!editable} />
        </div>
      </div>

      <div className={`xf${x.enabled ? "" : " xf--off"}`}>
        {x.fields.length ? (
          <div className="xf-head small muted" aria-hidden><span>Field</span><span>Type</span><span>What belongs here (the model reads this)</span><span /></div>
        ) : (
          <p className="small muted">No fields yet. Add one, or start from the order preset (name, phone, items, delivery).</p>
        )}
        <ol className="xf-list">
          {x.fields.map((f, i) => (
            <li key={i} className="xf-item">
              <div className="xf-row">
                <input className="input mono" aria-label={`Field ${i + 1} name`} placeholder="field_name" value={f.name} disabled={!editable}
                  aria-invalid={errs[`${i}`] ? true : undefined} onChange={(e) => update(i, { name: toName(e.target.value) })} />
                <select className="input" aria-label={`Field ${i + 1} type`} value={f.type} disabled={!editable} onChange={(e) => setType(i, e.target.value as FieldType)}>
                  {TYPES.map(([t, l]) => <option key={t} value={t}>{l}</option>)}
                </select>
                <input className="input" aria-label={`Field ${i + 1} description`} placeholder="The caller's full name" maxLength={200} value={f.description} disabled={!editable}
                  onChange={(e) => update(i, { description: e.target.value })} />
                {editable ? (
                  <span className="xf-acts">
                    <button type="button" className="btn btn--card btn--sm" aria-label={`Move ${f.name || "field"} up`} disabled={i === 0} onClick={() => move(i, -1)}>↑</button>
                    <button type="button" className="btn btn--card btn--sm" aria-label={`Move ${f.name || "field"} down`} disabled={i === x.fields.length - 1} onClick={() => move(i, 1)}>↓</button>
                    <button type="button" className="btn btn--card btn--sm" aria-label={`Remove ${f.name || "field"}`} onClick={() => setFields(x.fields.filter((_, k) => k !== i))}>✕</button>
                  </span>
                ) : <span />}
              </div>
              {errs[`${i}`] ? <p className="xf-err">{errs[`${i}`]}</p> : null}

              {f.type === "list" ? (
                <div className="xf-cols">
                  <p className="small muted">Columns of each row</p>
                  {f.item_fields.map((c, j) => (
                    <div key={j}>
                      <div className="xf-row xf-row--col">
                        <input className="input mono" aria-label={`${f.name} column ${j + 1} name`} placeholder="column_name" value={c.name} disabled={!editable}
                          aria-invalid={errs[`${i}.${j}`] ? true : undefined}
                          onChange={(e) => setCols(i, f.item_fields.map((k, n) => (n === j ? { ...k, name: toName(e.target.value) } : k)))} />
                        <select className="input" aria-label={`${f.name} column ${j + 1} type`} value={c.type} disabled={!editable}
                          onChange={(e) => setCols(i, f.item_fields.map((k, n) => (n === j ? { ...k, type: e.target.value as ItemField["type"] } : k)))}>
                          <option value="text">Text</option>
                          <option value="number">Number</option>
                        </select>
                        <input className="input" aria-label={`${f.name} column ${j + 1} description`} placeholder="How many" maxLength={200} value={c.description} disabled={!editable}
                          onChange={(e) => setCols(i, f.item_fields.map((k, n) => (n === j ? { ...k, description: e.target.value } : k)))} />
                        {editable ? (
                          <span className="xf-acts">
                            <button type="button" className="btn btn--card btn--sm" aria-label={`Remove column ${c.name || j + 1}`} disabled={f.item_fields.length === 1}
                              onClick={() => setCols(i, f.item_fields.filter((_, n) => n !== j))}>✕</button>
                          </span>
                        ) : <span />}
                      </div>
                      {errs[`${i}.${j}`] ? <p className="xf-err">{errs[`${i}.${j}`]}</p> : null}
                    </div>
                  ))}
                  {errs[`${i}.cols`] ? <p className="xf-err">{errs[`${i}.cols`]}</p> : null}
                  {editable && f.item_fields.length < MAX_COLS ? (
                    <button type="button" className="btn btn--card btn--sm" onClick={() => setCols(i, [...f.item_fields, blankCol()])}>+ Add a column</button>
                  ) : null}
                </div>
              ) : null}
            </li>
          ))}
        </ol>
        {editable && x.fields.length < MAX_FIELDS ? (
          <button type="button" className="btn btn--card btn--sm" onClick={() => onChange({ enabled: true, fields: [...x.fields, blankField()] })}>+ Add a field</button>
        ) : null}
        <p className="hint">Empty when the caller didn't say it: the model is told not to guess. Dates come out as YYYY-MM-DD, yes/no as true/false.</p>
      </div>
    </PanelBox>
  );
}
