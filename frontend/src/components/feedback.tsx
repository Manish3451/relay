// Two app-wide helpers: toasts ("Saved") and confirm dialogs ("Delete this agent?").
//
//   const toast = useToast();      toast("Published v8")
//   const confirm = useConfirm();  if (await confirm({ title: "Revoke key?", danger: true })) ...
import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";

type ToastItem = { id: number; text: string; tone: "ok" | "bad" };
type ConfirmOpts = { title: string; body?: ReactNode; confirmLabel?: string; danger?: boolean };
type Pending = ConfirmOpts & { resolve: (ok: boolean) => void };

const ToastCtx = createContext<(text: string, tone?: "ok" | "bad") => void>(() => {});
const ConfirmCtx = createContext<(o: ConfirmOpts) => Promise<boolean>>(async () => false);

export function FeedbackProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<ToastItem[]>([]);
  const [pending, setPending] = useState<Pending | null>(null);
  const seq = useRef(0);

  const toast = useCallback((text: string, tone: "ok" | "bad" = "ok") => {
    const id = ++seq.current;
    setToasts((t) => [...t, { id, text, tone }]);
    window.setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), 4200);
  }, []);

  const confirm = useCallback((o: ConfirmOpts) => new Promise<boolean>((resolve) => setPending({ ...o, resolve })), []);

  const close = (ok: boolean) => {
    pending?.resolve(ok);
    setPending(null);
  };

  return (
    <ToastCtx.Provider value={toast}>
      <ConfirmCtx.Provider value={confirm}>
        {children}
        <div className="toasts" aria-live="polite">
          {toasts.map((t) => (
            <div key={t.id} className={`toast stock${t.tone === "bad" ? " toast--bad" : ""}`}>
              {t.text}
            </div>
          ))}
        </div>
        {pending ? (
          <Dialog title={pending.title} onClose={() => close(false)}>
            {pending.body ? <div className="small">{pending.body}</div> : null}
            <div className="dialog-acts">
              <button type="button" className="btn btn--card" onClick={() => close(false)}>
                Keep it
              </button>
              <button type="button" className={pending.danger ? "btn btn--danger" : "btn btn--ink"} onClick={() => close(true)} autoFocus>
                {pending.confirmLabel ?? "Confirm"}
              </button>
            </div>
          </Dialog>
        ) : null}
      </ConfirmCtx.Provider>
    </ToastCtx.Provider>
  );
}

export function useToast() {
  return useContext(ToastCtx);
}

export function useConfirm() {
  return useContext(ConfirmCtx);
}

/** A modal on the native <dialog> element: focus trap, Escape and the backdrop come from the browser. */
export function Dialog({ title, onClose, children, wide }: {
  title: string;
  onClose: () => void;
  children: ReactNode;
  wide?: boolean;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const d = ref.current;
    if (d && !d.open) d.showModal();
    return () => d?.close();
  }, []);
  return (
    <dialog
      ref={ref}
      className={`dialog stock${wide ? " dialog--wide" : ""}`}
      aria-label={title}
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
      onClick={(e) => {
        if (e.target === ref.current) onClose();
      }}
    >
      <div className="dialog-inner">
        <header className="dialog-head">
          <h2>{title}</h2>
          <button type="button" className="btn btn--card btn--sm" onClick={onClose} aria-label="Close">
            Close
          </button>
        </header>
        {children}
      </div>
    </dialog>
  );
}
