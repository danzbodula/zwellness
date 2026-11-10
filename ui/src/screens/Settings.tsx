import { useState } from "react";
import { Link } from "react-router-dom";
import { Brain, ChevronLeft, ChevronRight, ClipboardCheck, Globe, Leaf, Library as LibraryIcon, Minus, NotebookPen, Plus, Users } from "lucide-react";
import { post, type Status } from "../api";
import { Group, PageHead, Segmented } from "../ui/kit";

type Theme = "system" | "light" | "dark";
const THEME_KEY = "momllm-theme";

function storedTheme(): Theme {
  try {
    const t = localStorage.getItem(THEME_KEY);
    return t === "light" || t === "dark" ? t : "system";
  } catch { return "system"; }
}

type TextSize = "standard" | "large";
const TEXT_KEY = "momllm-text";

function storedTextSize(): TextSize {
  try { return localStorage.getItem(TEXT_KEY) === "large" ? "large" : "standard"; } catch { return "standard"; }
}

// Larger text comes in steps, as a share of standard size. 120% is the default: body text from 17 to about 20 pt.
const SCALES = [110, 120, 130, 145, 160];
const SCALE_KEY = "momllm-text-scale";

function storedScale(): number {
  try {
    const n = Number(localStorage.getItem(SCALE_KEY));
    return SCALES.includes(n) ? n : 120;
  } catch { return 120; }
}

function applyScale(pct: number) {
  document.documentElement.style.setProperty("--text-scale", String(pct / 100));
}

export function Settings({ status }: { status: Status }) {
  const [theme, setTheme] = useState<Theme>(storedTheme);
  const [textSize, setTextSize] = useState<TextSize>(storedTextSize);
  const [scale, setScale] = useState<number>(storedScale);
  const step = (by: number) => {
    const next = SCALES[Math.min(SCALES.length - 1, Math.max(0, SCALES.indexOf(scale) + by))];
    setScale(next);
    applyScale(next);
    try { localStorage.setItem(SCALE_KEY, String(next)); } catch { /* not remembered */ }
  };
  // Larger text scales every size in the app by about a fifth: body text from 17 to 20 pt. Layout, spacing and
  // targets stay the same, so a line still holds a full sentence on a phone.
  const chooseText = (t: TextSize) => {
    setTextSize(t);
    if (t === "large") document.documentElement.dataset.text = "large";
    else delete document.documentElement.dataset.text;
    try { if (t === "large") localStorage.setItem(TEXT_KEY, t); else localStorage.removeItem(TEXT_KEY); } catch { /* not remembered */ }
  };
  const choose = (t: Theme) => {
    setTheme(t);
    if (t === "system") delete document.documentElement.dataset.theme;
    else document.documentElement.dataset.theme = t;
    try { if (t === "system") localStorage.removeItem(THEME_KEY); else localStorage.setItem(THEME_KEY, t); } catch { /* not remembered */ }
  };
  const signOut = async () => {
    try { await post("/logout"); } finally { window.location.reload(); }
  };
  const mode = status.environment === "dev" ? "Practice, with made-up notes and labs"
    : status.real_data_allowed ? "Your real notes and labs" : "Locked until the safety checklist passes";

  return (
    <div className="page">
      <Link className="back settings-back" to="/library"><ChevronLeft size={20} aria-hidden />Library</Link>
      <PageHead title="Settings" />
      <Group title="Appearance">
        <div className="list-row">
          <span className="row-main">Light or dark</span>
          <Segmented label="Appearance" value={theme} onChange={choose}
            options={[{ value: "system", label: "Automatic" }, { value: "light", label: "Light" }, { value: "dark", label: "Dark" }]} />
        </div>
        <div className="list-row">
          <span className="row-main">Text size</span>
          <Segmented label="Text size" value={textSize} onChange={chooseText}
            options={[{ value: "standard", label: "Standard" }, { value: "large", label: "Larger" }]} />
        </div>
        {textSize === "large" && (
          <div className="list-row">
            <span className="row-main">How much larger</span>
            <span className="stepper" role="group" aria-label="How much larger">
              <button type="button" className="icon-btn stepper-btn" onClick={() => step(-1)} disabled={scale === SCALES[0]}
                aria-label="Smaller"><Minus size={18} aria-hidden /></button>
              <span className="stepper-value" aria-live="polite">{scale}%</span>
              <button type="button" className="icon-btn stepper-btn" onClick={() => step(1)} disabled={scale === SCALES[SCALES.length - 1]}
                aria-label="Larger"><Plus size={18} aria-hidden /></button>
            </span>
          </div>
        )}
      </Group>
      <Group title="What it knows" foot="These also live in Library.">
        {[
          { to: "/memory", icon: Brain, label: "Your corrections", sub: "What you've taught it. They outrank every source." },
          { to: "/sources", icon: Leaf, label: "Where research comes from", sub: "The holistic lean, and sources you've blocked" },
          { to: "/books", icon: LibraryIcon, label: "Books and saved pages", sub: "Your shelves" },
        ].map((l) => (
          <Link key={l.to} to={l.to} className="list-row link-row">
            <span className="row-icon"><l.icon size={18} aria-hidden /></span>
            <span className="row-main"><span>{l.label}</span><span className="row-sub">{l.sub}</span></span>
            <ChevronRight size={18} className="chev" aria-hidden />
          </Link>
        ))}
      </Group>
      <Group title="This computer" foot="Everything runs here. Only research searches you approve ever leave it.">
        <div className="list-row"><span className="row-main">Mode</span><span className="row-value">{mode}</span></div>
        <div className="list-row"><span className="row-main">Working on</span><span className="row-value">{status.jobs_waiting ? `${status.jobs_waiting} ${status.jobs_waiting === 1 ? "task" : "tasks"}` : "Nothing right now"}</span></div>
        <div className="list-row"><span className="row-main">Search provider</span><span className="row-value">{status.web_search === "ready" ? "Connected" : "Free search (no key yet)"}</span></div>
      </Group>
      {status.environment === "dev" && (
        // Out of her app (D35): the answer review, the library builder and blog crawler, and the deferred notes and
        // clients screens. Shown in practice mode only, which is where the developer works.
        <Group title="Developer tools" foot="Practice mode only. These aren't part of her app.">
          {[
            { to: "/reviews", icon: ClipboardCheck, label: "Review answers", sub: "Z Wellness beside Claude, marked Good or Bad" },
            { to: "/web", icon: Globe, label: "Library builder and blog crawler", sub: "Build the library from the topic list, or go through a blog" },
            { to: "/notes", icon: NotebookPen, label: "Scanned notes", sub: "Deferred until a model reads handwriting well" },
            { to: "/clients", icon: Users, label: "Clients", sub: "Deferred with scanned notes" },
          ].map((l) => (
            <Link key={l.to} to={l.to} className="list-row link-row">
              <span className="row-icon"><l.icon size={18} aria-hidden /></span>
              <span className="row-main"><span>{l.label}</span><span className="row-sub">{l.sub}</span></span>
              <ChevronRight size={18} className="chev" aria-hidden />
            </Link>
          ))}
        </Group>
      )}
      <Group title="Account" foot="You stay signed in for 12 hours. Restarting Z Wellness signs you out.">
        <div className="list-row"><span className="row-main">Signed in on this browser</span><button className="btn btn-plain" onClick={signOut}>Sign out</button></div>
      </Group>
    </div>
  );
}
