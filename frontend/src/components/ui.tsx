// The small building blocks every page uses. They only add structure; the look is the mock-ups' CSS
// classes (panelbox, head-row, stats, tag, field, state, switch, groove) from styles/index.css.
import { useId, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes, type TextareaHTMLAttributes } from "react";

import type { ApiError } from "../api/client";

export function HeadRow({ title, sub, actions }: { title: ReactNode; sub?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="head-row">
      <div>
        <h1>{title}</h1>
        {sub ? <p>{sub}</p> : null}
      </div>
      {actions ? <div className="acts">{actions}</div> : null}
    </div>
  );
}

export function PanelBox({ title, right, children, id, bodyless }: {
  title: ReactNode;
  right?: ReactNode;
  children: ReactNode;
  id?: string;
  bodyless?: boolean;
}) {
  return (
    <section className="panelbox" id={id}>
      <header>
        <h2>{title}</h2>
        {right}
      </header>
      {bodyless ? children : <div className="body">{children}</div>}
    </section>
  );
}

export function Stats({ items }: { items: [string, ReactNode][] }) {
  return (
    <div className="stats">
      {items.map(([k, v]) => (
        <div key={k}>
          <span className="k">{k}</span>
          <span className="v">{v}</span>
        </div>
      ))}
    </div>
  );
}

export type Tone = "live" | "warn" | "bad" | "ok" | "off" | "";
export function Tag({ tone = "", children, title }: { tone?: Tone; children: ReactNode; title?: string }) {
  return (
    <span className={tone ? `tag tag--${tone}` : "tag"} title={title}>
      {children}
    </span>
  );
}

export function Loading({ label = "Loading" }: { label?: string }) {
  return (
    <div className="state" role="status" aria-label={label}>
      <div className="skel" style={{ width: "100%" }}>
        <span />
        <span />
        <span />
      </div>
    </div>
  );
}

export function Empty({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="state">
      <h2>{title}</h2>
      {children ? <p className="muted">{children}</p> : null}
      {action}
    </div>
  );
}

export function ErrorState({ error, retry }: { error: ApiError | Error; retry?: () => void }) {
  return (
    <div className="state state--error" role="alert">
      <h2>That did not load</h2>
      <p className="muted">{error.message}</p>
      {retry ? (
        <button type="button" className="btn btn--card btn--sm" onClick={retry}>
          Try again
        </button>
      ) : null}
    </div>
  );
}

/** Loading → error → empty → content, the order every list page needs. */
export function Async<T>({ state, empty, children }: {
  state: { data: T | undefined; error: ApiError | undefined; loading: boolean; refetch: () => Promise<void> };
  empty?: (data: T) => ReactNode | null;
  children: (data: T) => ReactNode;
}) {
  if (state.error && !state.data) return <ErrorState error={state.error} retry={() => void state.refetch()} />;
  if (state.data === undefined) return <Loading />;
  const e = empty?.(state.data);
  if (e) return <>{e}</>;
  return <>{children(state.data)}</>;
}

export function FormError({ error }: { error: ApiError | undefined }) {
  if (!error) return null;
  return (
    <p className="err" role="alert">
      {error.message}
    </p>
  );
}

type FieldBase = { label: ReactNode; hint?: ReactNode; error?: string; className?: string };

function useFieldIds(error?: string, hint?: ReactNode) {
  const id = useId();
  const describedBy = [error ? `${id}-err` : "", hint ? `${id}-hint` : ""].filter(Boolean).join(" ") || undefined;
  return { id, describedBy };
}

function FieldShell({ id, label, hint, error, className, children }: FieldBase & { id: string; children: ReactNode }) {
  return (
    <div className={className ? `field ${className}` : "field"}>
      <label htmlFor={id}>{label}</label>
      {children}
      {hint ? <span className="hint" id={`${id}-hint`}>{hint}</span> : null}
      {error ? <span className="err" id={`${id}-err`}>{error}</span> : null}
    </div>
  );
}

export function TextField({ label, hint, error, className, ...input }: FieldBase & InputHTMLAttributes<HTMLInputElement>) {
  const { id, describedBy } = useFieldIds(error, hint);
  return (
    <FieldShell id={id} label={label} hint={hint} error={error} className={className}>
      <input id={id} className="input" aria-invalid={error ? true : undefined} aria-describedby={describedBy} {...input} />
    </FieldShell>
  );
}

export function TextArea({ label, hint, error, className, ...input }: FieldBase & TextareaHTMLAttributes<HTMLTextAreaElement>) {
  const { id, describedBy } = useFieldIds(error, hint);
  return (
    <FieldShell id={id} label={label} hint={hint} error={error} className={className}>
      <textarea id={id} className="input" aria-invalid={error ? true : undefined} aria-describedby={describedBy} {...input} />
    </FieldShell>
  );
}

export function SelectField({ label, hint, error, className, children, ...input }: FieldBase &
  SelectHTMLAttributes<HTMLSelectElement> & { children: ReactNode }) {
  const { id, describedBy } = useFieldIds(error, hint);
  return (
    <FieldShell id={id} label={label} hint={hint} error={error} className={className}>
      <select id={id} className="input" aria-invalid={error ? true : undefined} aria-describedby={describedBy} {...input}>
        {children}
      </select>
    </FieldShell>
  );
}

export function Switch({ checked, onChange, label, disabled }: {
  checked: boolean;
  onChange: (next: boolean) => void;
  label: string;
  disabled?: boolean;
}) {
  return (
    <button
      type="button"
      className="switch"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      onClick={() => onChange(!checked)}
    />
  );
}

export function Groove<T extends string>({ value, options, onChange, label }: {
  value: T;
  options: [T, string][];
  onChange: (v: T) => void;
  label: string;
}) {
  return (
    <div className="groove" role="group" aria-label={label}>
      {options.map(([v, text]) => (
        <button key={v} type="button" aria-pressed={v === value} onClick={() => onChange(v)}>
          {text}
        </button>
      ))}
    </div>
  );
}

export function Pager({ total, limit, offset, onChange }: {
  total: number;
  limit: number;
  offset: number;
  onChange: (offset: number) => void;
}) {
  if (total <= limit) return null;
  const last = Math.min(total, offset + limit);
  return (
    <div className="pager">
      <span className="small muted">
        {offset + 1} to {last} of {total}
      </span>
      <button type="button" className="btn btn--card btn--sm" disabled={offset === 0} onClick={() => onChange(Math.max(0, offset - limit))}>
        Previous
      </button>
      <button type="button" className="btn btn--card btn--sm" disabled={last >= total} onClick={() => onChange(offset + limit)}>
        Next
      </button>
    </div>
  );
}

export function KV({ rows }: { rows: [string, ReactNode][] }) {
  return (
    <dl className="kv">
      {rows.map(([k, v]) => (
        <div key={k} style={{ display: "contents" }}>
          <dt>{k}</dt>
          <dd>{v}</dd>
        </div>
      ))}
    </dl>
  );
}
