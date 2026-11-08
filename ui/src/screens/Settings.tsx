import { useState } from "react";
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
  const mode = status.environment === "dev" ? "Practice, with made-up notes and labs"
    : status.real_data_allowed ? "Your real notes and labs" : "Locked until the safety checklist passes";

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
      <Group title="This computer" foot="Everything runs here. Only research searches you approve ever leave it.">
        <div className="list-row"><span className="row-main">Mode</span><span className="row-value">{mode}</span></div>
        <div className="list-row"><span className="row-main">Working on</span><span className="row-value">{status.jobs_waiting ? `${status.jobs_waiting} ${status.jobs_waiting === 1 ? "task" : "tasks"}` : "Nothing right now"}</span></div>
        <div className="list-row"><span className="row-main">General web search</span><span className="row-value">{status.web_search === "ready" ? "Ready" : "Not set up"}</span></div>
      </Group>
      <Group title="Account" foot="You stay signed in for 12 hours. Restarting Z Wellness signs you out.">
        <div className="list-row"><span className="row-main">Sign out</span><button className="btn btn-destructive" onClick={signOut}>Sign out</button></div>
      </Group>
    </div>
  );
}
