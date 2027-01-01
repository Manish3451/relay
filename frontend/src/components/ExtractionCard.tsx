// "What was captured": the call → JSON (backend/app/postcall/extract.py), shown as a readable card.
//
//   What was captured                      [Table | JSON] [Copy JSON] [Download]
//   Customer name   Dana Lee
//   Items           product              quantity  unit
//                   2.5 mm copper wire   200       metres
//
// Used on the call page; the full-screen test call's end screen reuses it.
import { useState } from "react";

import { titleCase } from "../lib/format";
import { useToast } from "./feedback";
import { PanelBox } from "./ui";

type Json = Record<string, unknown>;

function cell(v: unknown): string {
  if (v === null || v === undefined || v === "") return "—";
  if (typeof v === "boolean") return v ? "Yes" : "No";
  return String(v);
}

export function ExtractionCard({ data, callNumber, error }: { data: Json | null; callNumber: number; error?: string | null }) {
  const [raw, setRaw] = useState(false);
  const toast = useToast();
  const json = JSON.stringify(data, null, 2);

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(json);
      toast("JSON copied");
    } catch {
      toast("Couldn't copy: select the JSON and copy it", "bad");
    }
  };
  const download = () => {
    const url = URL.createObjectURL(new Blob([json], { type: "application/json" }));
    const a = Object.assign(document.createElement("a"), { href: url, download: `call-${callNumber}.json` });
    a.click();
    URL.revokeObjectURL(url);
  };

  if (!data) {
    return (
      <PanelBox title="What was captured">
        <p className="small muted">{error ? `Extraction failed: ${error}` : "Extracting… this takes a few seconds after the call ends."}</p>
      </PanelBox>
    );
  }

  const entries = Object.entries(data);
  return (
    <PanelBox title="What was captured" right={
      <div className="extract-acts">
        <button type="button" className="btn btn--card btn--sm" aria-pressed={raw} onClick={() => setRaw(!raw)}>{raw ? "Table" : "JSON"}</button>
        <button type="button" className="btn btn--card btn--sm" onClick={() => void copy()}>Copy JSON</button>
        <button type="button" className="btn btn--card btn--sm" onClick={download}>Download</button>
      </div>
    }>
      {raw ? (
        <pre className="extract-json">{json}</pre>
      ) : (
        <dl className="extract-kv">
          {entries.map(([k, v]) => (
            <div key={k} className={Array.isArray(v) ? "extract-row extract-row--list" : "extract-row"}>
              <dt>{titleCase(k)}</dt>
              <dd>{Array.isArray(v) ? <Rows rows={v as Json[]} /> : <span className={v == null ? "muted" : undefined}>{cell(v)}</span>}</dd>
            </div>
          ))}
        </dl>
      )}
    </PanelBox>
  );
}

function Rows({ rows }: { rows: Json[] }) {
  if (!rows.length) return <span className="muted">none</span>;
  const cols = Object.keys(rows[0] ?? {});
  return (
    <div className="tablewrap">
      <table className="t extract-table">
        <thead><tr>{cols.map((c) => <th key={c}>{titleCase(c)}</th>)}</tr></thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i}>{cols.map((c) => <td key={c} className={typeof r[c] === "number" ? "fig" : undefined}>{cell(r[c])}</td>)}</tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
