import { useState } from "react";
import type { Status } from "../api";
import { post } from "../api";
import { Group, PageHead, Segmented } from "../ui/kit";

type Theme = "system" | "light" | "dark";
const THEME_KEY = "momllm-theme";

function storedTheme(): Theme {
  try {
    const t = localStorage.getItem(THEME_KEY);
    return t === "light" || t === "dark" ? t : "system";
  } catch { return "system"; }
}

export function Settings({ status }: { status: Status }) {
  const [theme, setTheme] = useState<Theme>(storedTheme);
  const choose = (t: Theme) => {
    setTheme(t);
    if (t === "system") delete document.documentElement.dataset.theme;
    else document.documentElement.dataset.theme = t;
    try { if (t === "system") localStorage.removeItem(THEME_KEY); else localStorage.setItem(THEME_KEY, t); } catch { /* not remembered */ }
  };
  const signOut = async () => {
    try { await post("/logout"); } finally { window.location.reload(); }
  };

  return (
    <div className="page">
      <PageHead title="Settings" />
      <Group title="Appearance">
        <div className="list-row">
          <span className="row-main">Light or dark</span>
          <Segmented label="Appearance" value={theme} onChange={choose}
            options={[{ value: "system", label: "Automatic" }, { value: "light", label: "Light" }, { value: "dark", label: "Dark" }]} />
        </div>
      </Group>
      <Group title="This PC">
        <div className="list-row"><span className="row-main">Mode</span><span>{
          status.environment === "dev" ? "Practice: fake data only"
            : status.real_data_allowed ? "Real notes and labs" : "Locked until the safety checklist passes"}</span></div>
        <div className="list-row"><span className="row-main">Model loaded now</span><span className="mono small">{status.loaded_model ?? "none"}</span></div>
        <div className="list-row"><span className="row-main">Jobs waiting</span><span className="num">{status.jobs_waiting}</span></div>
        <div className="list-row"><span className="row-main">Web search</span><span>{status.web_search === "ready" ? "Ready" : "Needs a key"}</span></div>
      </Group>
      <Group title="Account" foot="Sessions last 12 hours. Restarting Z Wellness on the PC signs everyone out.">
        <div className="list-row"><span className="row-main">Sign out of Z Wellness</span><button className="btn btn-plain btn-danger" onClick={signOut}>Sign out</button></div>
      </Group>
    </div>
  );
}
