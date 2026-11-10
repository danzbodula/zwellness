import { useEffect, useState, type FormEvent } from "react";
import { Link, Navigate, NavLink, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  BookOpenText, FlaskConical, Library as LibraryIcon, MessageCircle, Plus, Search, Settings as SettingsIcon, WifiOff,
  type LucideIcon,
} from "lucide-react";
import { api, ApiError, message, post, SIGNED_OUT, type Status } from "./api";
import { EmptyState, ErrorText } from "./ui/kit";
import { ChatPage, Home } from "./screens/Ask";
import { ChatsPage, SidebarRecents } from "./screens/Chats";
import { NoteReview, Notes } from "./screens/Notes";
import { LabDetail, Labs } from "./screens/Labs";
import { ProtocolPage, Protocols } from "./screens/Protocols";
import { Doses } from "./screens/Doses";
import { Library, LIBRARY_PATHS } from "./screens/Library";
import { Research } from "./screens/Research";
import { WebResearch } from "./screens/WebResearch";
import { Reviews } from "./screens/Reviews";
import { Sources } from "./screens/Sources";
import { Memory } from "./screens/Memory";
import { ClientPage, Clients } from "./screens/Clients";
import { Books } from "./screens/Books";
import { Settings } from "./screens/Settings";

export function useStatus() {
  return useQuery({ queryKey: ["status"], queryFn: () => api<Status>("/status"), refetchInterval: 15_000 });
}

export function App() {
  const queries = useQueryClient();
  const nav = useNavigate();
  const status = useStatus();
  const [signedOut, setSignedOut] = useState(false);
  useEffect(() => {
    const on = () => setSignedOut(true);
    window.addEventListener(SIGNED_OUT, on);
    return () => window.removeEventListener(SIGNED_OUT, on);
  }, []);

  const needsSignIn = signedOut || (status.error instanceof ApiError && status.error.status === 401);
  if (needsSignIn) {
    // Signing in always opens on the greeting, with what's new and what to do next, not on an old chat.
    return <SignIn onDone={() => { setSignedOut(false); queries.clear(); nav("/", { replace: true, state: { fresh: true } }); status.refetch(); }} />;
  }
  if (status.isPending) return <div className="splash" aria-busy="true"><img src="./leaf.svg" alt="" width={48} height={48} /></div>;
  if (status.isError) {
    return (
      <div className="splash">
        <EmptyState icon={<WifiOff size={40} />} title="Can't reach Z Wellness"
          action={<button className="btn btn-filled" onClick={() => status.refetch()}>Try again</button>}>
          Check that the computer it runs on is switched on. On the Mac, keep the connect window open.
        </EmptyState>
      </div>
    );
  }
  return <Shell status={status.data} />;
}

type Section = { to: string; label: string; icon: LucideIcon; end?: boolean; count?: number; counts?: string; also?: string[]; tabAlso?: string[] };

/** Four places, everything else one tap away inside Library. Scanned notes and the clients page are deferred
 * (D35): their screens stay reachable by address and from Settings in practice mode, but not from her navigation. */
function sections(status: Status): Section[] {
  return [
    { to: "/", label: "Ask", icon: MessageCircle, end: true, also: ["/chat"] },
    { to: "/labs", label: "Labs", icon: FlaskConical },
    { to: "/protocols", label: "Protocols", icon: BookOpenText, count: status.protocols.drafts + status.protocols.due_for_research, counts: "drafts to read or protocols due" },
    { to: "/library", label: "Library", icon: LibraryIcon, count: status.searches_waiting, counts: "searches waiting for your OK", also: LIBRARY_PATHS, tabAlso: ["/settings"] },
  ];
}

function Shell({ status }: { status: Status }) {
  const location = useLocation();
  const nav = useNavigate();
  const all = sections(status);
  // A new screen opens at its top, never at the last screen's scroll position.
  useEffect(() => { document.getElementById("main")?.scrollTo({ top: 0 }); }, [location.pathname]);
  const isOn = (s: Section, active: boolean, tab: boolean) =>
    active || !![...(s.also ?? []), ...(tab ? s.tabAlso ?? [] : [])].some((p) => location.pathname.startsWith(p));
  const link = (s: Section, className: string, size: number) => (
    <NavLink to={s.to} end={s.end} className={({ isActive }) => `${className} ${isOn(s, isActive, className === "tab") ? "on" : ""}`}>
      <s.icon size={size} aria-hidden />
      <span className="nav-label">{s.label}</span>
      {!!s.count && <span className="nav-count" aria-label={`${s.count} ${s.counts ?? "waiting"}`} title={`${s.count} ${s.counts ?? "waiting"}`}>{s.count}</span>}
    </NavLink>
  );
  return (
    <div className="shell">
      <nav className="sidebar" aria-label="Z Wellness">
        <Link className="brand" to="/" title="Back to your chat"><img src="./leaf.svg" alt="" width={30} height={30} /><span>Z Wellness</span></Link>
        <ul>
          {all.map((s) => (
            <li key={s.to} className={s.to === "/" ? "nav-ask" : undefined}>
              {link(s, "nav-item", 20)}
              {s.to === "/" && <button className="icon-btn nav-new" aria-label="New chat" title="New chat"
                onClick={() => nav("/", { state: { fresh: true } })}><Plus size={18} /></button>}
            </li>
          ))}
        </ul>
        <SidebarRecents />
        <div className="sidebar-foot">
          {status.environment === "dev" && <p><b>Practice mode.</b> Made-up notes and labs only.</p>}
          <NavLink to="/settings" className={({ isActive }) => `nav-item ${isActive ? "on" : ""}`}>
            <SettingsIcon size={20} aria-hidden /><span className="nav-label">Settings</span>
          </NavLink>
        </div>
      </nav>
      <main className="main" id="main">
        <Routes>
          <Route index element={<Home status={status} />} />
          <Route path="ask" element={<Navigate to="/" replace />} />
          <Route path="chat/:id" element={<ChatPage />} />
          <Route path="chats" element={<ChatsPage />} />
          <Route path="notes" element={<Notes />} />
          <Route path="notes/:id" element={<NoteReview />} />
          <Route path="labs" element={<Labs />} />
          <Route path="labs/:id" element={<LabDetail />} />
          <Route path="protocols" element={<Protocols />} />
          <Route path="protocols/:name" element={<ProtocolPage />} />
          <Route path="library" element={<Library status={status} />} />
          <Route path="research" element={<Research />} />
          <Route path="web" element={<WebResearch engine={status.web_engine} />} />
          <Route path="reviews" element={<Reviews />} />
          <Route path="sources" element={<Sources />} />
          <Route path="memory" element={<Memory />} />
          <Route path="doses" element={<Doses />} />
          <Route path="clients" element={<Clients />} />
          <Route path="clients/:name" element={<ClientPage />} />
          <Route path="books" element={<Books />} />
          <Route path="settings" element={<Settings status={status} />} />
          <Route path="*" element={<div className="page"><EmptyState icon={<Search size={40} />} title="Nothing here"
            action={<Link className="btn btn-filled" to="/">Go to Ask</Link>}>This page doesn't exist.</EmptyState></div>} />
        </Routes>
      </main>
      <nav className="tabbar" aria-label="Z Wellness">
        {all.map((s) => <span key={s.to} className="tab-wrap">{link(s, "tab", 22)}</span>)}
      </nav>
    </div>
  );
}

function SignIn({ onDone }: { onDone: () => void }) {
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>("");
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      await post("/login", { password });
      onDone();
    } catch (err) {
      setError(message(err));
      setBusy(false);
    }
  };
  return (
    <div className="signin">
      <form className="signin-card" onSubmit={submit}>
        <img src="./leaf.svg" alt="" width={56} height={56} />
        <h1>Z Wellness</h1>
        <p className="page-sub">Your holistic practice, kept on your own computer.</p>
        <input className="input" type="password" autoComplete="current-password" placeholder="Password" aria-label="Password"
          value={password} onChange={(e) => setPassword(e.target.value)} autoFocus />
        <button className="btn btn-filled btn-block" disabled={busy || !password}>{busy ? "Signing in…" : "Sign in"}</button>
        <ErrorText error={error} />
        <p className="signin-note">Notes, labs and questions never leave this computer.</p>
      </form>
    </div>
  );
}
