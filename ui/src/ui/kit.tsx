import { useEffect, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { Link } from "react-router-dom";
import { BookOpen, ChevronLeft, CircleAlert, CircleCheck, Ellipsis, FlaskConical, Info, Leaf, Stethoscope, TriangleAlert } from "lucide-react";
import type { Category } from "../api";

/** The shared pieces every screen is built from, following the z-wellness-design skill. */

export function PageHead({ title, sub, actions, back }: { title: string; sub?: ReactNode; actions?: ReactNode; back?: { to: string; label: string } }) {
  return (
    <>
      {back && <Link className="back" to={back.to}><ChevronLeft size={20} aria-hidden />{back.label}</Link>}
      <header className="page-head">
        <div>
          <h1>{title}</h1>
          {sub && <div className="page-sub">{sub}</div>}
        </div>
        {actions && <div className="page-actions">{actions}</div>}
      </header>
    </>
  );
}

export function Group({ title, children, foot, actions, icons }: { title?: string; children: ReactNode; foot?: ReactNode; actions?: ReactNode; icons?: boolean }) {
  return (
    <section className="group">
      {(title || actions) && (
        <div className="group-head">
          {title && <h2 className="group-title">{title}</h2>}
          {actions}
        </div>
      )}
      <div className={`card list ${icons ? "with-icons" : ""}`}>{children}</div>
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

const BANNER_ICON = { info: Info, ok: CircleCheck, attention: TriangleAlert, failed: CircleAlert };

export function Banner({ tone = "info", children, action }: { tone?: "info" | "attention" | "failed" | "ok"; children: ReactNode; action?: ReactNode }) {
  const Icon = BANNER_ICON[tone];
  return (
    <div className={`banner banner-${tone}`} role={tone === "failed" ? "alert" : "status"}>
      <Icon size={18} aria-hidden />
      <div className="banner-body">{children}{action && <div>{action}</div>}</div>
    </div>
  );
}

/** A short notice that a change was saved, shown wherever she is on the page. The change itself also shows in
 * place, so nothing important lives only in this notice. */
export function Toast({ children, onDone }: { children: ReactNode; onDone: () => void }) {
  useEffect(() => { const t = setTimeout(onDone, 5000); return () => clearTimeout(t); }, [onDone]);
  return <div className="toast" role="status"><CircleCheck size={18} aria-hidden />{children}</div>;
}

/** Where in a source a point comes from: its page, or for a book without pages (an EPUB) its entry, such as
 * Culpeper's "Camomile". A web article's section is its own title, so it isn't repeated. */
export function CitedPlace({ page, section, title }: { page?: string; section?: string; title: string }) {
  if (page) return <span className="muted">, p. {page}</span>;
  const s = (section ?? "").trim().replace(/[.:]+$/, "");
  if (!s || title.toLowerCase().includes(s.toLowerCase())) return null;
  const shown = s === s.toUpperCase() ? s.toLowerCase().replace(/(^|\s)\S/g, (m) => m.toUpperCase()) : s;
  return <span className="muted">, “{shown}”</span>;
}

/** The passage a source was cited for, one tap away, so a point can be checked without leaving the page. */
export function Passage({ texts }: { texts: (string | undefined)[] }) {
  const shown = [...new Set(texts.filter((t): t is string => !!t))];
  if (!shown.length) return null;
  return (
    <details className="passage">
      <summary>{shown.length === 1 ? "Show the passage" : `Show the ${shown.length} passages`}</summary>
      {shown.map((t, i) => <blockquote key={i}>{t}</blockquote>)}
    </details>
  );
}

export type Tone = "ok" | "attention" | "failed" | "progress" | "neutral";

export function StatusLabel({ tone, children }: { tone: Tone; children: ReactNode }) {
  return <span className={`status status-${tone}`}><span className="dot" aria-hidden />{children}</span>;
}

const CATEGORY_NAMES: Record<string, string> = {
  holistic: "Holistic", research: "Research", conventional: "Conventional", contested: "Contested", mixed: "Mixed", unknown: "Unlisted",
};

export function CategoryTag({ category }: { category: Category | string }) {
  const known = category in CATEGORY_NAMES ? category : "unknown";
  return <span className={`tag cat-${known}`}><span className="dot" aria-hidden />{CATEGORY_NAMES[known]}</span>;
}

/** Every kind of source carries a mark as well as its color, so kinds never rest on color alone. */
const KIND_ICON = { yours: BookOpen, holistic: Leaf, research: FlaskConical, contested: TriangleAlert, conventional: Stethoscope };

/** A source's evidence label as a tag, colored by what kind of source it is. */
export function EvidenceTag({ label }: { label: string }) {
  if (!label) return null;
  const l = label.toLowerCase();
  const kind = l.includes("contested") ? "contested"
    : l.includes("her ") || l.includes("saved page") ? "yours"
    : l.includes("holistic") ? "holistic"
    : /review|trial|study|research|evidence|government|journal|database/.test(l) ? "research"
    : "conventional";
  // Labels written about her ("Her reference book") read as hers on her own screen.
  const text = kind === "contested" ? "Contested: verify before use" : label.replace(/^Her /, "Your ");
  const KindIcon = KIND_ICON[kind];
  return <span className={`tag cat-${kind}`} title={label}><KindIcon size={12} aria-hidden />{text}</span>;
}

/** Quiet progress: what's happening and for how long. No looping animation, per the design skill. */
export function Working({ label, since }: { label: string; since?: number }) {
  const secs = useSeconds(since);
  const line = useRef<HTMLDivElement>(null);
  useEffect(() => { line.current?.scrollIntoView({ block: "nearest", behavior: "smooth" }); }, []);
  return (
    <div className="working" role="status" ref={line}>
      <Leaf size={18} aria-hidden className="text-ok" />
      <span>{label}…</span>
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

/** A sheet, as on iOS: Cancel leading, the title centered, the one action trailing. */
export function Sheet({ title, onClose, children, action, wide, cancelLabel = "Cancel", done, lead }: {
  title: string; onClose: () => void; children: ReactNode; action?: ReactNode; wide?: boolean; cancelLabel?: string;
  /** A sheet with nothing to confirm ends with this on the trailing side instead of Cancel on the leading side. */
  done?: string;
  /** What sits on the leading side when the sheet ends with Done. */
  lead?: ReactNode;
}) {
  const panel = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const prev = document.activeElement as HTMLElement | null;
    panel.current?.querySelector<HTMLElement>(".sheet-body textarea, .sheet-body input, .sheet-body select")?.focus();
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", key);
    return () => { window.removeEventListener("keydown", key); prev?.focus(); };
  }, [onClose]);
  return createPortal(
    <div className="scrim" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className={`sheet ${wide ? "sheet-wide" : ""}`} role="dialog" aria-modal="true" aria-label={title} ref={panel}>
        <div className="sheet-head">
          {done ? <div>{lead}</div> : <button className="btn btn-plain" onClick={onClose}>{cancelLabel}</button>}
          <h2>{title}</h2>
          <div className="sheet-action">{done ? <button className="btn btn-plain strong" onClick={onClose}>{done}</button> : action}</div>
        </div>
        <div className="sheet-body">{children}</div>
      </div>
    </div>,
    document.body,
  );
}

/** A "…" button with a short menu of less-used actions, so they're one tap away instead of always on screen. */
export function MenuButton({ label, items, quiet }: { label: string; items: { label: string; onSelect: () => void; destructive?: boolean }[]; quiet?: boolean }) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const away = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    window.addEventListener("mousedown", away);
    window.addEventListener("keydown", key);
    return () => { window.removeEventListener("mousedown", away); window.removeEventListener("keydown", key); };
  }, [open]);
  return (
    <div className="menu" ref={box}>
      <button className={quiet ? "icon-btn menu-quiet" : "btn btn-gray"} aria-haspopup="menu" aria-expanded={open} aria-label={label} title={label} onClick={() => setOpen((o) => !o)}>
        <Ellipsis size={quiet ? 18 : 20} aria-hidden />
      </button>
      {open && (
        <div className="menu-pop" role="menu">
          {items.map((item) => (
            <button key={item.label} role="menuitem" className={`menu-item ${item.destructive ? "destructive" : ""}`}
              onClick={() => { setOpen(false); item.onSelect(); }}>{item.label}</button>
          ))}
        </div>
      )}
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
  // A non-breaking space keeps "12:20 PM" on one line at large text sizes.
  if (days <= 0) return `today, ${d.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }).replace(/\s/g, " ")}`;
  if (days === 1) return "yesterday";
  if (days < 7) return `${days} days ago`;
  return d.toLocaleDateString([], { month: "short", day: "numeric", year: d.getFullYear() === new Date().getFullYear() ? undefined : "numeric" });
}
