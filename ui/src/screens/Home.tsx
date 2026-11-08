import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { BookOpenText, ChevronRight, FlaskConical, NotebookPen, RefreshCw, Search } from "lucide-react";
import type { Status } from "../api";
import { Banner, PageHead } from "../ui/kit";

function greeting(): string {
  const h = new Date().getHours();
  return h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
}

export function Home({ status }: { status: Status }) {
  const nav = useNavigate();
  const [question, setQuestion] = useState("");
  const ask = (e: FormEvent) => {
    e.preventDefault();
    if (question.trim()) nav("/ask", { state: { question: question.trim() } });
  };

  const todo = [
    { n: status.notes.transcribed ?? 0, to: "/notes", icon: NotebookPen, one: "note to review", many: "notes to review" },
    { n: status.protocols.drafts, to: "/protocols", icon: BookOpenText, one: "draft protocol waiting", many: "draft protocols waiting" },
    { n: status.protocols.due_for_research, to: "/protocols", icon: RefreshCw, one: "protocol due for fresh research", many: "protocols due for fresh research" },
    { n: status.searches_waiting, to: "/research", icon: Search, one: "search waiting for your OK", many: "searches waiting for your OK" },
    { n: status.notes.failed ?? 0, to: "/notes", icon: NotebookPen, one: "scan that couldn't be read", many: "scans that couldn't be read" },
  ].filter((t) => t.n > 0);

  return (
    <div className="page">
      <PageHead title={greeting()} sub="Here's what's waiting for you." />

      <form className="ask-bar" onSubmit={ask}>
        <input className="input" placeholder="Ask about an herb, a pattern, a protocol…" aria-label="Ask a question"
          value={question} onChange={(e) => setQuestion(e.target.value)} />
        <button className="btn btn-primary" disabled={!question.trim()}>Ask</button>
      </form>

      <section className="group">
        <h2 className="group-title">Needs you</h2>
        {todo.length === 0 ? (
          <div className="card card-pad muted">Nothing waiting. You're all caught up.</div>
        ) : (
          <div className="card list">
            {todo.map(({ n, to, icon: Icon, one, many }) => (
              <Link key={one} to={to} className="list-row link-row">
                <span className="row-icon"><Icon size={18} /></span>
                <span className="row-main"><span><b className="num">{n}</b> {n === 1 ? one : many}</span></span>
                <ChevronRight size={16} className="chev" />
              </Link>
            ))}
          </div>
        )}
      </section>

      <section className="group">
        <h2 className="group-title">Your library</h2>
        <div className="stats">
          <Link to="/protocols" className="stat"><b>{status.protocols.saved}</b><span>Protocols</span></Link>
          <Link to="/books" className="stat"><b>{status.sources.indexed}</b><span>Books and pages</span></Link>
          <Link to="/sources" className="stat"><b>{status.site_index.articles.toLocaleString()}</b><span>Site articles</span></Link>
          <Link to="/memory" className="stat"><b>{status.corrections}</b><span>Corrections</span></Link>
          <Link to="/labs" className="stat"><b>{status.labs}</b><span>Lab panels</span></Link>
        </div>
      </section>

      {status.site_index.due && !status.site_index.downloading && (
        <Banner tone="attention" action={<Link className="btn btn-tinted" to="/sources">Update</Link>}>
          The holistic site articles haven't been updated in over a month.
        </Banner>
      )}
      {status.web_search !== "ready" && (
        <p className="group-foot"><FlaskConical size={13} /> Web search needs a key before it can be used. The research sites and your books work without one.</p>
      )}
    </div>
  );
}
