// Pick one contact: type part of a name or number, choose from the matches (GET /v1/contacts?q=).
import { useState } from "react";

import { contactsApi } from "../api/crm";
import type { Contact } from "../api/types";
import { fmtPhone } from "../lib/format";
import { useApi } from "../lib/useApi";
import { SelectField, TextField } from "./ui";

export function ContactPicker({ value, onChange, error }: { value: string; onChange: (id: string, c?: Contact) => void; error?: string }) {
  const [q, setQ] = useState("");
  const found = useApi(() => contactsApi.list({ q, limit: 25 }), [q]);
  const items = found.data?.items ?? [];
  return (
    <div className="formgrid">
      <TextField label="Find a contact" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Name or number" />
      <SelectField label="Contact" value={value} error={error} onChange={(e) => onChange(e.target.value, items.find((c) => c.id === e.target.value))}>
        <option value="">{found.loading ? "Searching…" : items.length ? "Choose…" : "No match"}</option>
        {items.map((c) => (
          <option key={c.id} value={c.id}>
            {c.name || "No name"}, {fmtPhone(c.phone_e164)}{c.dnc ? " (do not call)" : ""}
          </option>
        ))}
      </SelectField>
    </div>
  );
}
