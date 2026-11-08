import { useEffect, useRef, useState, type ReactNode } from "react";
import { X } from "lucide-react";
import type { Category } from "../api";

/** The shared pieces every screen is built from, in Z Studio's style. */

export function PageHead({ title, sub, actions }: { title: string; sub?: ReactNode; actions?: ReactNode }) {
  return (
    <header className="page-head">
      <div>
        <h1>{title}</h1>
        {sub && <p className="page-sub">{sub}</p>}
      </div>
      {actions && <div className="page-actions">{actions}</div>}
    </header>
  );
}

export function Group({ title, children, foot, actions }: { title?: string; children: ReactNode; foot?: ReactNode; actions?: ReactNode }) {
  return (
    <section className="group">
      {(title || actions) && (
        <div className="group-head">
          {title && <h2 className="group-title">{title}</h2>}
          {actions}
        </div>
      )}
      <div className="card">{children}</div>
      {foot && <p className="group-foot">{foot}</p>}
    </section>
  );
}

export function EmptyState({ icon, title, children, action }: { icon: ReactNode; title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="empty">
      <div className="empty-icon">{icon}</div>
      <h2>{title}</h2>
      {children && <p>{children}</p>}
      {action}
    </div>
  );
}

export function Banner({ tone = "info", children, action }: { tone?: "info" | "attention" | "failed" | "ok"; children: ReactNode; action?: ReactNode }) {
  return (
    <div className={`banner banner-${tone}`} role={tone === "failed" ? "alert" : "status"}>
      <div>{children}</div>
      {action}
    </div>
  );
}

export type Tone = "ok" | "attention" | "failed" | "progress" | "neutral";

export function StatusLabel({ tone, children }: { tone: Tone; children: ReactNode }) {
  return <span className={`status status-${tone}`}><span className="dot" />{children}</span>;
}

const CATEGORY_NAMES: Record<string, string> = {
  holistic: "Holistic", research: "Research", conventional: "Conventional", contested: "Contested", mixed: "Mixed", unknown: "Unlisted",
};

export function CategoryPill({ category }: { category: Category | string }) {
  const known = category in CATEGORY_NAMES ? category : "unknown";
  return <span className={`pill cat-${known}`}><span className="dot" />{CATEGORY_NAMES[known]}</span>;
}

/** Quiet progress: a pulsing leaf and what's happening, with the time so far. */
export function Working({ label, since }: { label: string; since?: number }) {
  const secs = useSeconds(since);
  return (
    <div className="working" role="status">
      <img src="./leaf.svg" alt="" className="working-leaf" />
      <span>{label}</span>
      {since !== undefined && <span className="working-time">{secs}s</span>}
    </div>
  );
}

function useSeconds(since?: number): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (since === undefined) return;
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, [since]);
  return since === undefined ? 0 : Math.max(0, Math.round((now - since) / 1000));
}

export function ErrorText({ error }: { error: unknown }) {
  if (!error) return null;
  return <p className="error-text" role="alert">{error instanceof Error ? error.message : String(error)}</p>;
}

export function Sheet({ title, onClose, children, footer, wide }: { title: string; onClose: () => void; children: ReactNode; footer?: ReactNode; wide?: boolean }) {
  const panel = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const prev = document.activeElement as HTMLElement | null;
    panel.current?.querySelector<HTMLElement>("textarea, input, button:not(.sheet-close)")?.focus();
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", key);
    return () => { window.removeEventListener("keydown", key); prev?.focus(); };
  }, [onClose]);
  return (
    <div className="scrim" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className={`sheet ${wide ? "sheet-wide" : ""}`} role="dialog" aria-modal="true" aria-label={title} ref={panel}>
        <div className="sheet-head">
          <h2>{title}</h2>
          <button className="icon-btn sheet-close" onClick={onClose} aria-label="Close"><X size={18} /></button>
        </div>
        <div className="sheet-body">{children}</div>
        {footer && <div className="sheet-foot">{footer}</div>}
      </div>
    </div>
  );
}

export function Field({ label, hint, children }: { label: string; hint?: ReactNode; children: ReactNode }) {
  return (
    <label className="field-row">
      <span className="field-label">{label}</span>
      {children}
      {hint && <span className="field-hint">{hint}</span>}
    </label>
  );
}

export function Toggle({ checked, onChange, label, disabled }: { checked: boolean; onChange: (v: boolean) => void; label: string; disabled?: boolean }) {
  return (
    <button type="button" role="switch" aria-checked={checked} aria-label={label} disabled={disabled}
      className={`toggle ${checked ? "on" : ""}`} onClick={() => onChange(!checked)} />
  );
}

export function Segmented<T extends string>({ options, value, onChange, label }: { options: { value: T; label: string }[]; value: T; onChange: (v: T) => void; label: string }) {
  return (
    <div className="segmented" role="radiogroup" aria-label={label}>
      {options.map((o) => (
        <button key={o.value} type="button" role="radio" aria-checked={o.value === value}
          className={o.value === value ? "on" : ""} onClick={() => onChange(o.value)}>{o.label}</button>
      ))}
    </div>
  );
}

export function when(iso: string | null | undefined): string {
  if (!iso) return "never";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  const days = Math.floor((Date.now() - d.getTime()) / 86_400_000);
  if (days <= 0) return `today, ${d.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}`;
  if (days === 1) return "yesterday";
  if (days < 7) return `${days} days ago`;
  return d.toLocaleDateString([], { month: "short", day: "numeric", year: d.getFullYear() === new Date().getFullYear() ? undefined : "numeric" });
}
