// What agents may quote. A document is split into passages and indexed when saved; "Try a question" runs the
// exact search the search_knowledge tool runs during a call.
import { useState, type FormEvent } from "react";

import { agentsApi, kbApi } from "../../api/agents";
import type { KbDocument } from "../../api/types";
import { Dialog, useConfirm, useToast } from "../../components/feedback";
import { KbTag } from "../../components/status";
import { Async, Empty, FormError, HeadRow, PanelBox, SelectField, TextArea, TextField } from "../../components/ui";
import { fmtWhen } from "../../lib/format";
import { useOrg } from "../../lib/org";
import { useApi, useMutation } from "../../lib/useApi";

export function Knowledge() {
  const docs = useApi(() => kbApi.list(), []);
  const agents = useApi(() => agentsApi.list(), []);
  const { can } = useOrg();
  const [editing, setEditing] = useState<KbDocument | "new" | null>(null);
  const agentName = (id: string | null) => (id ? (agents.data?.find((a) => a.id === id)?.name ?? "one agent") : "All agents");
  const failed = docs.data?.items.filter((d) => d.status === "failed") ?? [];

  return (
    <>
      <HeadRow
        title="Knowledge base"
        sub="What agents may quote when callers ask questions. Answers must cite a passage."
        actions={can("member") ? <button type="button" className="btn btn--ink" onClick={() => setEditing("new")}>Add document</button> : null}
      />
      <div className="two">
        <Async
          state={docs}
          empty={(d) => d.items.length ? null : (
            <Empty title="No documents yet" action={can("member") ? <button type="button" className="btn btn--card btn--sm" onClick={() => setEditing("new")}>Add your first document</button> : null}>
              Paste your services, prices, opening times or policies. Agents answer from these and nothing else.
            </Empty>
          )}
        >
          {(d) => (
            <div className="panelbox">
              <div className="tablewrap">
                <table className="t">
                  <thead><tr><th>Document</th><th>Used by</th><th className="fig">Passages</th><th>Updated</th><th>Status</th></tr></thead>
                  <tbody>
                    {d.items.map((doc) => (
                      <tr key={doc.id} className="go" onClick={() => setEditing(doc)}>
                        <td><a href={`#doc-${doc.id}`} onClick={(e) => { e.preventDefault(); setEditing(doc); }}>{doc.title}</a><span className="sub">{doc.source}</span></td>
                        <td>{agentName(doc.agent_id)}</td>
                        <td className="fig">{doc.chunk_count}</td>
                        <td>{fmtWhen(doc.updated_at)}</td>
                        <td><KbTag status={doc.status} /></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </Async>
        <div style={{ display: "grid", gap: "var(--space-lg)" }}>
          <TryQuestion />
          {failed.map((doc) => (
            <div className="state state--error" key={doc.id}>
              <h2>{doc.title} could not be read</h2>
              <p className="muted">It has no text the index could use. Paste the text instead, then save.</p>
              <button type="button" className="btn btn--card btn--sm" onClick={() => setEditing(doc)}>Edit document</button>
            </div>
          ))}
        </div>
      </div>
      {editing ? (
        <DocDialog
          doc={editing === "new" ? null : editing}
          agents={agents.data ?? []}
          onClose={() => setEditing(null)}
          onSaved={() => { setEditing(null); void docs.refetch(); }}
        />
      ) : null}
    </>
  );
}

function TryQuestion() {
  const [q, setQ] = useState("");
  const search = useMutation((query: string) => kbApi.search({ query, k: 3 }));
  const [hits, setHits] = useState<Awaited<ReturnType<typeof kbApi.search>>["hits"] | null>(null);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const r = await search.run(q);
    if (r) setHits(r.hits);
  };
  return (
    <PanelBox title="Try a question">
      <form onSubmit={(e) => void submit(e)} style={{ display: "grid", gap: "var(--space-sm)" }}>
        <TextField label="Question" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Do you work on weekends?" />
        <div><button type="submit" className="btn btn--card btn--sm" disabled={!q.trim() || search.busy}>{search.busy ? "Searching…" : "Search"}</button></div>
      </form>
      <FormError error={search.error} />
      {hits && !hits.length ? <div className="notice">No passage matches. The agent would say it does not know and offer a person.</div> : null}
      {hits?.map((h) => (
        <div className="notice" key={h.chunk_id}>
          {h.text} <span className="muted">From {h.title}, score {h.score.toFixed(2)}.</span>
        </div>
      ))}
    </PanelBox>
  );
}

function DocDialog({ doc, agents, onClose, onSaved }: {
  doc: KbDocument | null;
  agents: { id: string; name: string }[];
  onClose: () => void;
  onSaved: () => void;
}) {
  const detail = useApi(() => kbApi.get(doc?.id ?? ""), [doc?.id], { enabled: !!doc });
  const { can } = useOrg();
  const toast = useToast();
  const confirm = useConfirm();
  const [title, setTitle] = useState(doc?.title ?? "");
  const [content, setContent] = useState<string | null>(null);
  const [agentId, setAgentId] = useState(doc?.agent_id ?? "");
  const text = content ?? detail.data?.content ?? "";
  const save = useMutation(async () => {
    if (doc) await kbApi.update(doc.id, { title, content: text });
    else await kbApi.create({ title, content: text, agent_id: agentId || null });
    return true;
  });
  const reindex = useMutation(() => kbApi.reindex(doc?.id ?? ""));

  return (
    <Dialog wide title={doc ? doc.title : "Add document"} onClose={onClose}>
      <form
        style={{ display: "grid", gap: "var(--space-md)" }}
        onSubmit={async (e) => {
          e.preventDefault();
          if (await save.run()) {
            toast(doc ? "Saved and re-indexed" : "Document indexed");
            onSaved();
          }
        }}
      >
        <div className="formgrid">
          <TextField label="Title" value={title} onChange={(e) => setTitle(e.target.value)} required error={save.error?.fields.title} />
          <SelectField label="Used by" value={agentId} onChange={(e) => setAgentId(e.target.value)} disabled={!!doc} hint={doc ? "Fixed after creation." : undefined}>
            <option value="">All agents</option>
            {agents.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
          </SelectField>
        </div>
        <TextArea label="Text" rows={14} value={text} onChange={(e) => setContent(e.target.value)} required error={save.error?.fields.content}
          hint={doc && detail.loading ? "Loading the text…" : "Plain text. Short paragraphs make better passages."} />
        <FormError error={save.error ?? reindex.error} />
        <div className="dialog-acts">
          {doc && can("member") ? (
            <>
              <button type="button" className="btn btn--danger" onClick={async () => {
                if (!(await confirm({ title: `Delete ${doc.title}?`, body: "Agents stop quoting it at once.", confirmLabel: "Delete", danger: true }))) return;
                try { await kbApi.remove(doc.id); onSaved(); } catch (err) { toast(err instanceof Error ? err.message : "Could not delete", "bad"); }
              }}>Delete</button>
              <button type="button" className="btn btn--card" disabled={reindex.busy} onClick={async () => { if (await reindex.run()) { toast("Re-indexed"); onSaved(); } }}>Re-index</button>
            </>
          ) : null}
          <button type="button" className="btn btn--card" onClick={onClose}>Cancel</button>
          {can("member") ? <button type="submit" className="btn btn--ink" disabled={save.busy || !title.trim() || !text.trim()}>{save.busy ? "Indexing…" : "Save"}</button> : null}
        </div>
      </form>
    </Dialog>
  );
}
