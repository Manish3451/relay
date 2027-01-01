// The agent's whole prompt, readable and editable in one place.
//
//   ┌ Prompt ─────────────────────── [Reset to default] [Full screen] ┐
//   │ WHO YOU ARE …                                                    │  grows with the text
//   │ HOW A CALL GOES 1. … 2. …                                        │
//   └ 1,862 / 8,000 · Used by the LLM brain ────────────────── ⌘S save ┘
//
// Every job (template) starts with a full prompt (backend/app/agents/templates.py). "Reset to default" puts that
// back; "Full screen" opens a big editor for long edits. Only the LLM brain reads the prompt: the free rule brain
// follows the flow states, and the hint says so.
import { useLayoutEffect, useRef, useState } from "react";

import { agentsApi } from "../api/agents";
import type { AgentTemplate } from "../api/types";
import { useApi } from "../lib/useApi";
import { Dialog, useConfirm } from "./feedback";

const MAX = 8000; // AgentSpec.prompt max_length

function useAutoGrow(value: string) {
  const ref = useRef<HTMLTextAreaElement>(null);
  useLayoutEffect(() => {
    const t = ref.current;
    if (!t) return;
    t.style.height = "auto";
    t.style.height = `${t.scrollHeight + 2}px`;
  }, [value]);
  return ref;
}

export function PromptEditor({ value, template, onChange, disabled, error, llmOn }: {
  value: string;
  template: AgentTemplate;
  onChange: (prompt: string) => void;
  disabled?: boolean;
  error?: string;
  llmOn: boolean;
}) {
  const templates = useApi(() => agentsApi.templates(), []);
  const confirm = useConfirm();
  const [full, setFull] = useState(false);
  const inline = useAutoGrow(value);
  const def = templates.data?.find((t) => t.template === template);
  const isDefault = def ? def.spec.prompt === value : true;

  const reset = async () => {
    if (!def) return;
    const ok = await confirm({
      title: "Reset the prompt?",
      body: `Your prompt is replaced with the ${def.name} default. Nothing is saved until you press Save draft.`,
      confirmLabel: "Reset prompt",
    });
    if (ok) onChange(def.spec.prompt);
  };

  const count = `${value.length.toLocaleString()} / ${MAX.toLocaleString()}`;
  const hint = llmOn
    ? "The LLM brain follows this prompt on every call."
    : "Used by the LLM brain. The free rule brain follows the flow below, not this text.";

  return (
    <div className="field prompted">
      <div className="prompted-head">
        <label htmlFor="agent-prompt">Prompt: who the agent is, how it sounds, how a call goes</label>
        <div className="prompted-acts">
          {!disabled && def && !isDefault ? (
            <button type="button" className="btn btn--card btn--sm" onClick={() => void reset()}>Reset to default</button>
          ) : null}
          <button type="button" className="btn btn--card btn--sm" onClick={() => setFull(true)}>Full screen</button>
        </div>
      </div>
      <textarea id="agent-prompt" ref={inline} className="input prompted-text" value={value} maxLength={MAX}
        spellCheck onChange={(e) => onChange(e.target.value)} disabled={disabled} aria-invalid={error ? true : undefined}
        aria-describedby="agent-prompt-hint" />
      <div className="prompted-foot" id="agent-prompt-hint">
        <span className="hint">{isDefault && def ? `The ${def.name} default. ` : ""}{hint}</span>
        <span className="hint prompted-count">{count}</span>
      </div>
      {error ? <span className="err">{error}</span> : null}

      {full ? (
        <Dialog title="Edit the prompt" onClose={() => setFull(false)} wide>
          <FullEditor value={value} onChange={onChange} disabled={disabled} count={count} onDone={() => setFull(false)} />
        </Dialog>
      ) : null}
    </div>
  );
}

function FullEditor({ value, onChange, disabled, count, onDone }: {
  value: string; onChange: (p: string) => void; disabled?: boolean; count: string; onDone: () => void;
}) {
  return (
    <div className="prompted-full">
      <span className="hint">Changes apply as you type. Esc or Done to close; Save draft keeps them.</span>
      <textarea className="input prompted-text prompted-text--full" value={value} maxLength={MAX} spellCheck autoFocus
        aria-label="Prompt" onChange={(e) => onChange(e.target.value)} disabled={disabled} />
      <div className="prompted-foot">
        <span className="hint prompted-count">{count}</span>
        <button type="button" className="btn btn--ink" onClick={onDone}>Done</button>
      </div>
    </div>
  );
}
