import { useState } from "react";
import { Link } from "react-router-dom";
import { Brain, ChevronLeft, ChevronRight, Leaf, Library as LibraryIcon } from "lucide-react";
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

export function Settings({ status }: { status: Status }) {
  const [theme, setTheme] = useState<Theme>(storedTheme);
  const [textSize, setTextSize] = useState<TextSize>(storedTextSize);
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
        <div className="list-row"><span className="row-main">General web search</span><span className="row-value">{status.web_search === "ready" ? "Ready" : "Not set up"}</span></div>
      </Group>
      <Group title="Account" foot="You stay signed in for 12 hours. Restarting Z Wellness signs you out.">
        <div className="list-row"><span className="row-main">Signed in on this browser</span><button className="btn btn-plain" onClick={signOut}>Sign out</button></div>
      </Group>
    </div>
  );
}
