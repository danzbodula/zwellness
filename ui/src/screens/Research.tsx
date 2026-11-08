import { useState, type FormEvent } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, ChevronDown, ChevronRight, Search, ShieldCheck } from "lucide-react";
import { api, message, post, waitForJob, type Job, type Proposal } from "../api";
import { Banner, EmptyState, ErrorText, PageHead, StatusLabel, Working, when } from "../ui/kit";

/** Searches waiting for her OK. Each shows the exact words that would leave this PC, and runs only when approved. */
export function SearchApproval({ proposals, next }: {
  proposals: Proposal[];
  /** What happens once the searches have run, such as writing the protocol. */
  next?: { label: string; run: () => void };
}) {
  const queries = useQueryClient();
  const [state, setState] = useState<Record<string, "running" | "done" | "skipped" | string>>({});
  const [since, setSince] = useState<number>();
  const pending = proposals.filter((p) => p.status === "waiting" && !state[p.id]);

  const approve = async (list: Proposal[]) => {
    setSince(Date.now());
    for (const p of list) {
      setState((s) => ({ ...s, [p.id]: "running" }));
      try {
        await waitForJob<Proposal>(await post<Job>(`/research/proposals/${p.id}/approve`));
        setState((s) => ({ ...s, [p.id]: "done" }));
      } catch (e) {
        setState((s) => ({ ...s, [p.id]: message(e) }));
      }
    }
    setSince(undefined);
    queries.invalidateQueries({ queryKey: ["proposals"] });
    queries.invalidateQueries({ queryKey: ["status"] });
  };
  const running = Object.values(state).includes("running");

  return (
    <div className="approvals">
      <p className="small muted"><ShieldCheck size={14} /> Only these exact words are sent. No names, numbers or dates can be included.</p>
      <div className="card list">
        {proposals.map((p) => {
          const s = state[p.id];
          return (
            <div key={p.id} className="list-row">
              <span className="row-main">
                <span className="query">“{p.query}”</span>
                <span className="row-sub">{p.sources.length} source{p.sources.length === 1 ? "" : "s"}: {p.sources.join(", ")}</span>
              </span>
              {s === "running" ? <StatusLabel tone="progress">Searching</StatusLabel>
                : s === "done" ? <StatusLabel tone="ok">Done</StatusLabel>
                : s === "skipped" ? <StatusLabel tone="neutral">Skipped</StatusLabel>
                : s ? <StatusLabel tone="failed">{s}</StatusLabel>
                : p.status !== "waiting" ? <StatusLabel tone="ok">Done</StatusLabel>
                : <span className="row-buttons">
                    <button className="btn btn-plain" disabled={running} onClick={() => setState((st) => ({ ...st, [p.id]: "skipped" }))}>Skip</button>
                    <button className="btn btn-tinted" disabled={running} onClick={() => approve([p])}><Check size={15} /> Send</button>
                  </span>}
            </div>
          );
        })}
      </div>
      {since !== undefined && <Working label="Searching the approved sources" since={since} />}
      {pending.length > 0 && (
        <div className="row-actions">
          <button className="btn btn-primary" disabled={running} onClick={async () => { await approve(pending); next?.run(); }}>
            {next ? `Send ${pending.length === 1 ? "it" : "all"} and ${next.label.toLowerCase()}` : `Send ${pending.length === 1 ? "it" : `all ${pending.length}`}`}
          </button>
        </div>
      )}
      {pending.length === 0 && !running && next && (
        <div className="row-actions"><button className="btn btn-primary" onClick={next.run}>{next.label}</button></div>
      )}
    </div>
  );
}

export function Research() {
  const queries = useQueryClient();
  const proposals = useQuery({ queryKey: ["proposals"], queryFn: () => api<Proposal[]>("/research/proposals") });
  const [topic, setTopic] = useState("");
  const [error, setError] = useState("");
  const [open, setOpen] = useState<string | null>(null);

  const propose = async (e: FormEvent) => {
    e.preventDefault();
    setError("");
    try {
      await post<Proposal>("/research/proposals", { query: topic.trim() });
      setTopic("");
      queries.invalidateQueries({ queryKey: ["proposals"] });
      queries.invalidateQueries({ queryKey: ["status"] });
    } catch (err) { setError(message(err)); }
  };

  const all = proposals.data ?? [];
  const waiting = all.filter((p) => p.status === "waiting");
  const done = all.filter((p) => p.status === "done").reverse();

  return (
    <div className="page">
      <PageHead title="Research" sub="Searches go out only with your OK, word for word. What comes back is shelved for your answers and protocols." />
      <form className="ask-bar" onSubmit={propose}>
        <input className="input" placeholder="A topic to research, like “berberine insulin resistance”" aria-label="Topic to research"
          value={topic} onChange={(e) => setTopic(e.target.value)} />
        <button className="btn btn-primary" disabled={!topic.trim()}>Prepare search</button>
      </form>
      <ErrorText error={error || proposals.error} />

      <section className="group">
        <h2 className="group-title">Waiting for your OK</h2>
        {proposals.isPending ? <Working label="Loading" />
          : waiting.length === 0 ? <div className="card card-pad muted">Nothing waiting.</div>
          : <SearchApproval proposals={waiting} />}
      </section>
      {waiting.some((p) => p.build_id) && (
        <Banner tone="info">Searches made for a protocol are written up from that protocol's page after they run.</Banner>
      )}

      <section className="group">
        <h2 className="group-title">Past searches</h2>
        {done.length === 0 ? (
          <EmptyState icon={<Search size={40} />} title="No searches yet">Approved searches and what they found appear here.</EmptyState>
        ) : (
          <div className="card list">
            {done.map((p) => {
              const found = Object.values(p.results ?? {}).reduce((n, r) => n + r.titles.length, 0);
              const isOpen = open === p.id;
              return (
                <div key={p.id} className="list-block">
                  <button className="list-row link-row" onClick={() => setOpen(isOpen ? null : p.id)} aria-expanded={isOpen}>
                    <span className="row-main"><span className="query">“{p.query}”</span>
                      <span className="row-sub">{when(p.created_at)} · {found} found</span></span>
                    {isOpen ? <ChevronDown size={16} className="chev" /> : <ChevronRight size={16} className="chev" />}
                  </button>
                  {isOpen && (
                    <div className="results">
                      {Object.entries(p.results ?? {}).map(([source, r]) => (
                        <div key={source} className="result-source">
                          <b>{source}</b>{" "}
                          {r.status === "ok" ? <span className="muted small">{r.titles.length} found</span> : <span className="small text-attention">{r.reason}</span>}
                          {r.titles.length > 0 && <ul>{r.titles.map((t, i) => <li key={i}>{t}</li>)}</ul>}
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </section>
    </div>
  );
}
