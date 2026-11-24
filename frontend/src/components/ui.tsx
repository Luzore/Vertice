// The small pieces every panel is built from.
import { useEffect, useId, useRef, useState, type FormEvent, type ReactNode } from "react";

export function Panel({
  id,
  title,
  hint,
  aside,
  children,
  className = "",
}: {
  id: string;
  title: string;
  hint?: string;
  aside?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section
      id={id}
      data-panel={id}
      aria-labelledby={`${id}-title`}
      className={`rounded-2xl border border-line bg-panel/90 shadow-[0_1px_0_rgb(255_255_255/0.03)_inset] ${className}`}
    >
      <header className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 border-b border-line-soft px-4 py-3 sm:px-5">
        <div className="min-w-0">
          <h2 id={`${id}-title`} className="text-[15px] font-semibold tracking-tight text-text">
            {title}
          </h2>
          {hint ? <p className="text-[13px] text-muted">{hint}</p> : null}
        </div>
        {aside ? <div className="flex items-center gap-2 text-[13px] text-soft">{aside}</div> : null}
      </header>
      <div className="p-4 sm:p-5">{children}</div>
    </section>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="rounded-xl border border-dashed border-line px-4 py-6 text-center text-[14px] text-muted">{children}</p>;
}

const PILL: Record<string, string> = {
  ok: "border-gain/40 bg-gain-soft text-gain",
  warn: "border-warn/40 bg-warn-soft text-warn",
  bad: "border-loss/40 bg-loss-soft text-loss",
  info: "border-accent/40 bg-accent-soft text-accent",
  neutral: "border-line bg-raised text-soft",
};

export function Pill({ tone = "neutral", children, title }: { tone?: keyof typeof PILL; children: ReactNode; title?: string }) {
  return (
    <span
      title={title}
      className={`inline-flex items-center gap-1 whitespace-nowrap rounded-full border px-2 py-0.5 text-[11px] font-semibold uppercase tracking-wide ${PILL[tone]}`}
    >
      {children}
    </span>
  );
}

const BUTTON: Record<string, string> = {
  primary: "bg-accent text-ink hover:bg-[#8bbaff] font-semibold",
  ghost: "border border-line bg-raised text-text hover:border-accent/60",
  danger: "bg-loss text-ink hover:bg-[#ff8a96] font-semibold",
  quiet: "text-soft hover:text-text underline-offset-4 hover:underline",
};

export function Button({
  variant = "ghost",
  children,
  className = "",
  ...rest
}: React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: keyof typeof BUTTON }) {
  return (
    <button
      type="button"
      {...rest}
      className={`inline-flex min-h-9 items-center justify-center gap-1.5 rounded-lg px-3 py-1.5 text-[14px] transition-colors disabled:cursor-not-allowed disabled:opacity-50 ${BUTTON[variant]} ${className}`}
    >
      {children}
    </button>
  );
}

export function Stat({ label, children, title }: { label: string; children: ReactNode; title?: string }) {
  return (
    <div className="min-w-0" title={title}>
      <div className="label">{label}</div>
      <div className="num truncate text-[15px] font-medium text-text">{children}</div>
    </div>
  );
}

/** A modal dialog with a form. Escape and the backdrop close it. */
export function Dialog({
  title,
  children,
  onClose,
  onSubmit,
  submitLabel,
  busy,
  error,
  danger = false,
}: {
  title: string;
  children: ReactNode;
  onClose: () => void;
  onSubmit: () => void | Promise<void>;
  submitLabel: string;
  busy?: boolean;
  error?: string | null;
  danger?: boolean;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  useEffect(() => {
    const dialog = ref.current;
    if (dialog && !dialog.open) dialog.showModal?.();
    return () => dialog?.close?.();
  }, []);
  const submit = (event: FormEvent) => {
    event.preventDefault();
    void onSubmit();
  };
  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      onCancel={onClose}
      onClick={(event) => {
        if (event.target === ref.current) onClose();
      }}
      className="m-auto w-[min(92vw,28rem)] rounded-2xl border border-line bg-panel p-0 text-text backdrop:bg-ink/75 backdrop:backdrop-blur-sm"
    >
      <form onSubmit={submit} className="p-5">
        <h3 id={titleId} className="text-[17px] font-semibold tracking-tight">
          {title}
        </h3>
        <div className="mt-3 space-y-3 text-[14px] text-soft">{children}</div>
        {error ? (
          <p role="alert" className="mt-3 rounded-lg border border-loss/40 bg-loss-soft px-3 py-2 text-[14px] text-loss">
            {error}
          </p>
        ) : null}
        <div className="mt-5 flex justify-end gap-2">
          <Button onClick={onClose}>Cancelar</Button>
          <Button type="submit" variant={danger ? "danger" : "primary"} disabled={busy}>
            {busy ? "Guardando…" : submitLabel}
          </Button>
        </div>
      </form>
    </dialog>
  );
}

export function Field({
  label,
  hint,
  children,
}: {
  label: string;
  hint?: string;
  children: ReactNode;
}) {
  return (
    <label className="block">
      <span className="mb-1 block text-[13px] font-medium text-text">{label}</span>
      {children}
      {hint ? <span className="mt-1 block text-[12px] text-muted">{hint}</span> : null}
    </label>
  );
}

export const inputClass =
  "num w-full rounded-lg border border-line bg-deep px-3 py-2 text-[15px] text-text placeholder:text-muted focus:border-accent focus:outline-none";

/** Runs an action and keeps its busy and error state for a dialog. */
export function useAction(): {
  busy: boolean;
  error: string | null;
  run: (action: () => Promise<unknown>, done?: () => void) => Promise<void>;
  reset: () => void;
} {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const run = async (action: () => Promise<unknown>, done?: () => void) => {
    setBusy(true);
    setError(null);
    try {
      await action();
      done?.();
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : "no se pudo guardar");
    } finally {
      setBusy(false);
    }
  };
  return { busy, error, run, reset: () => setError(null) };
}

export function parseNumber(text: string): number {
  return Number(text.replace(",", ".").replace(/[^\d.]/g, ""));
}
