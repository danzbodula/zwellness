import { useEffect, useState, type FormEvent } from "react";
import { NavLink, Route, Routes } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  BookOpenText, Brain, FlaskConical, House, Library, MessageCircle, NotebookPen, Search, Settings as SettingsIcon,
  SlidersHorizontal, WifiOff,
} from "lucide-react";
import { api, ApiError, message, post, SIGNED_OUT, type Status } from "./api";
import { EmptyState, ErrorText } from "./ui/kit";
import { Home } from "./screens/Home";
import { Ask } from "./screens/Ask";
import { NoteReview, Notes } from "./screens/Notes";
import { LabDetail, Labs } from "./screens/Labs";
import { ProtocolPage, Protocols } from "./screens/Protocols";
import { Research } from "./screens/Research";
import { Sources } from "./screens/Sources";
import { Memory } from "./screens/Memory";
import { Books } from "./screens/Books";
import { Settings } from "./screens/Settings";

export function useStatus() {
  return useQuery({ queryKey: ["status"], queryFn: () => api<Status>("/status"), refetchInterval: 15_000 });
}

export function App() {
  const queries = useQueryClient();
  const status = useStatus();
  const [signedOut, setSignedOut] = useState(false);
  useEffect(() => {
    const on = () => setSignedOut(true);
    window.addEventListener(SIGNED_OUT, on);
    return () => window.removeEventListener(SIGNED_OUT, on);
  }, []);

  const needsSignIn = signedOut || (status.error instanceof ApiError && status.error.status === 401);
  if (needsSignIn) {
    return <SignIn onDone={() => { setSignedOut(false); queries.clear(); status.refetch(); }} />;
  }
  if (status.isPending) return <div className="splash"><img src="./leaf.svg" alt="" className="working-leaf" /></div>;
  if (status.isError) {
    return (
      <div className="splash">
        <EmptyState icon={<WifiOff size={44} />} title="Can't reach Z Wellness"
          action={<button className="btn btn-primary" onClick={() => status.refetch()}>Try again</button>}>
          Check that the PC is on and Z Wellness is running. On the Mac, keep the connect window open.
        </EmptyState>
      </div>
    );
  }
  return <Shell status={status.data} />;
}

function Shell({ status }: { status: Status }) {
  const waitingNotes = status.notes.transcribed ?? 0;
  const protocolsWaiting = status.protocols.drafts + status.protocols.due_for_research;
  const nav = [
    { to: "/", label: "Home", icon: House, end: true },
    { to: "/ask", label: "Ask", icon: MessageCircle },
    { to: "/notes", label: "Notes", icon: NotebookPen, count: waitingNotes },
    { to: "/labs", label: "Labs", icon: FlaskConical },
    { to: "/protocols", label: "Protocols", icon: BookOpenText, count: protocolsWaiting },
    { to: "/research", label: "Research", icon: Search, count: status.searches_waiting },
    { to: "/sources", label: "Sources", icon: SlidersHorizontal },
    { to: "/memory", label: "Memory", icon: Brain },
    { to: "/books", label: "Books", icon: Library },
    { to: "/settings", label: "Settings", icon: SettingsIcon },
  ];
  return (
    <div className="shell">
      <nav className="sidebar" aria-label="Z Wellness">
        <div className="brand"><img src="./leaf.svg" alt="" width={28} height={28} /><span>Z Wellness</span></div>
        <ul>
          {nav.map(({ to, label, icon: Icon, end, count }) => (
            <li key={to}>
              <NavLink to={to} end={end} className={({ isActive }) => `nav-item ${isActive ? "on" : ""}`}>
                <Icon size={18} aria-hidden />
                <span className="nav-label">{label}</span>
                {!!count && <span className="nav-count" aria-label={`${count} waiting`}>{count}</span>}
              </NavLink>
            </li>
          ))}
        </ul>
        {status.environment === "dev" && <p className="sidebar-foot">Practice mode: fake notes and labs only</p>}
      </nav>
      <main className="main" id="main">
        <Routes>
          <Route index element={<Home status={status} />} />
          <Route path="ask" element={<Ask />} />
          <Route path="notes" element={<Notes />} />
          <Route path="notes/:id" element={<NoteReview />} />
          <Route path="labs" element={<Labs />} />
          <Route path="labs/:id" element={<LabDetail />} />
          <Route path="protocols" element={<Protocols />} />
          <Route path="protocols/:name" element={<ProtocolPage />} />
          <Route path="research" element={<Research />} />
          <Route path="sources" element={<Sources />} />
          <Route path="memory" element={<Memory />} />
          <Route path="books" element={<Books />} />
          <Route path="settings" element={<Settings status={status} />} />
          <Route path="*" element={<EmptyState icon={<Search size={44} />} title="Nothing here">This page doesn't exist.</EmptyState>} />
        </Routes>
      </main>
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
        <p className="page-sub">Sign in to your holistic assistant.</p>
        <input className="input" type="password" autoComplete="current-password" placeholder="Password" aria-label="Password"
          value={password} onChange={(e) => setPassword(e.target.value)} autoFocus />
        <button className="btn btn-primary btn-block" disabled={busy || !password}>{busy ? "Signing in…" : "Sign in"}</button>
        {error && <ErrorText error={error} />}
      </form>
    </div>
  );
}
