import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronDown, ChevronRight, Search, ShieldCheck } from "lucide-react";
import { api, del, message, post, waitForJob, type Job, type Proposal, type Sources } from "../api";
import { Banner, EmptyState, ErrorText, PageHead, StatusLabel, Working, when } from "../ui/kit";

/** Friendly names for where a search goes, from her sources settings. */
function useSourceNames(): (name: string) => string {
  const sources = useQuery({ queryKey: ["sources"], queryFn: () => api<Sources>("/sources"), staleTime: 60_000 });
  const names = new Map((sources.data?.sources ?? []).map((s) => [s.name, s.label]));
  return (name) => names.get(name) ?? name;
}

/** Searches waiting for her OK. Each shows the exact words that would leave this computer, and runs only when sent. */
export function SearchApproval({ proposals: all, next }: {
  proposals: Proposal[];
  /** What happens once the searches have run, such as writing the protocol. */
  next?: { label: string; run: () => void };
}) {
  const queries = useQueryClient();
  const sourceName = useSourceNames();
  const [state, setState] = useState<Record<string, "running" | "done" | "dismissed" | string>>({});
  const [since, setSince] = useState<number>();
  // The same words are shown once. Sending them covers every copy, so nothing goes out twice.
  const seen = new Set<string>();
  const proposals = all.filter((p) => {
    const words = p.query.toLowerCase().split(/\s+/).join(" ");
    if (seen.has(words)) return false;
    seen.add(words);
    return true;
  });
  const pending = proposals.filter((p) => p.status === "waiting" && !state[p.id]);

  const refresh = () => {
    queries.invalidateQueries({ queryKey: ["proposals"] });
    queries.invalidateQueries({ queryKey: ["builds"] });
    queries.invalidateQueries({ queryKey: ["status"] });
  };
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
    refresh();
  };
  const dismiss = async (p: Proposal) => {
    try {
      await post(`/research/proposals/${p.id}/dismiss`);
      setState((s) => ({ ...s, [p.id]: "dismissed" }));
      refresh();
    } catch (e) { setState((s) => ({ ...s, [p.id]: message(e) })); }
  };
  const running = Object.values(state).includes("running");

  return (
    <div className="approvals">
      <p className="footnote muted"><ShieldCheck size={14} aria-hidden /> Only these exact words are sent. No names, numbers or dates can be included. Your downloaded holistic site articles are always searched too, on this computer.</p>
      <div className="card list">
        {proposals.map((p) => {
          const s = state[p.id];
          return (
            <div key={p.id} className="list-row">
              <span className="row-main">
                <span className="query">“{p.query}”</span>
                <details className="disclosure row-sub">
                  <summary>Goes to {p.sources.length} {p.sources.length === 1 ? "source" : "sources"} ›</summary>
                  {p.sources.map(sourceName).join(", ")}
                </details>
              </span>
              {s === "running" ? <StatusLabel tone="progress">Searching</StatusLabel>
                : s === "done" ? <StatusLabel tone="ok">Sent</StatusLabel>
                : s === "dismissed" ? <StatusLabel tone="neutral">Not sent</StatusLabel>
                : s ? <StatusLabel tone="failed">{s}</StatusLabel>
                : p.status === "done" ? <StatusLabel tone="ok">Sent</StatusLabel>
                : p.status === "dismissed" ? <StatusLabel tone="neutral">Not sent</StatusLabel>
                : p.status === "reused" ? <StatusLabel tone="ok">Already searched this week, not sent again</StatusLabel>
                : <span className="row-buttons">
                    <button className="btn btn-plain" disabled={running} onClick={() => dismiss(p)}>Don't send</button>
                    <button className="btn btn-tinted" disabled={running} onClick={() => approve([p])}>Send it</button>
                  </span>}
            </div>
          );
        })}
      </div>
      {since !== undefined && <Working label="Searching the approved sources" since={since} />}
      {pending.length > 0 && (
        <div className="row-actions">
          <button className="btn btn-filled" disabled={running} onClick={async () => { await approve(pending); next?.run(); }}>
            {next ? `Send ${pending.length === 1 ? "it" : "all"} and ${next.label.toLowerCase()}` : `Send ${pending.length === 1 ? "it" : `all ${pending.length}`}`}
          </button>
        </div>
      )}
      {pending.length === 0 && !running && next && (
        <div className="row-actions"><button className="btn btn-filled" onClick={next.run}>{next.label}</button></div>
      )}
    </div>
  );
}

type Build = { build_id: string; kind: "protocol" | "refresh" | "disagree"; protocol: string | null; title: string; waiting: number; done: number };

const BUILD_TITLE: Record<Build["kind"], (b: Build) => string> = {
  protocol: (b) => `For a new protocol: ${b.title}`,
  refresh: (b) => `Fresh research for ${b.title}`,
  disagree: (b) => `Other approaches for ${b.title}`,
};
const BUILD_NEXT: Record<Build["kind"], string> = { protocol: "Write the protocol", refresh: "Check for changes", disagree: "Rewrite the protocol" };

/** One unfinished protocol job: its searches, then the step that turns them into a draft. */
function BuildGroup({ build, proposals }: { build: Build; proposals: Proposal[] }) {
  const nav = useNavigate();
  const queries = useQueryClient();
  const [since, setSince] = useState<number>();
  const [error, setError] = useState("");
  const finish = async () => {
    setSince(Date.now()); setError("");
    try {
      if (build.kind === "protocol") {
        const draft = await waitForJob<{ name: string }>(await post<Job>(`/protocols/build/${build.build_id}/write`));
        nav(`/protocols/${draft.name}`);
      } else if (build.kind === "refresh") {
        await waitForJob(await post<Job>(`/protocols/refresh/${build.build_id}/finish`));
        nav(`/protocols/${build.protocol}`);
      } else {
        await waitForJob(await post<Job>(`/protocols/${build.protocol}/revise`));
        nav(`/protocols/${build.protocol}`);
      }
      queries.invalidateQueries();
    } catch (e) { setError(message(e)); setSince(undefined); }
  };
  const setAside = async () => {
    try { await del(`/protocols/builds/${build.build_id}`); queries.invalidateQueries(); } catch (e) { setError(message(e)); }
  };
  return (
    <section className="group">
      <div className="group-head">
        <h2 className="group-title">{BUILD_TITLE[build.kind](build)}</h2>
        <button className="btn btn-plain btn-small" onClick={setAside} disabled={since !== undefined}>Set aside</button>
      </div>
      {since !== undefined ? <Working label={`${BUILD_NEXT[build.kind]}. This takes a few minutes`} since={since} />
        : proposals.length > 0 ? <SearchApproval proposals={proposals} next={{ label: BUILD_NEXT[build.kind], run: finish }} />
        : <Banner tone="info" action={<button className="btn btn-filled btn-small" onClick={finish}>{BUILD_NEXT[build.kind]}</button>}>
            {build.done ? `${build.done} ${build.done === 1 ? "search was" : "searches were"} sent, but this was never finished.` : "No searches were sent. It can still be written from your library."}
          </Banner>}
      <ErrorText error={error} />
    </section>
  );
}

/** One line of the outbound log: what left this PC, and when. Never what came back. */
type Sent = { at: string; via: string; query?: string; url?: string; provider?: string };

export function Research() {
  const queries = useQueryClient();
  const proposals = useQuery({ queryKey: ["proposals"], queryFn: () => api<Proposal[]>("/research/proposals") });
  const builds = useQuery({ queryKey: ["builds"], queryFn: () => api<Build[]>("/protocols/builds") });
  // The outbound log: every search and page address the web engine sent, from Search and from saving a page.
  const sent = useQuery({ queryKey: ["sent"], queryFn: () => api<Sent[]>("/research/sent") });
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
  const openBuilds = builds.data ?? [];
  const inBuild = new Set(openBuilds.map((b) => b.build_id));
  // Waiting searches outside an open build, one row per set of words (SearchApproval drops the copies).
  const waiting = all.filter((p) => p.status === "waiting" && !(p.build_id && inBuild.has(p.build_id)));
  const done = all.filter((p) => p.status === "done").reverse();
  const engineSent = (sent.data ?? []).filter((e) => e.via !== "approved");  // approved searches are listed above

  return (
    <div className="page">
      <PageHead title="Searches" back={{ to: "/library", label: "Library" }}
        sub="Searches go out only with your OK, word for word. What comes back is added to your library for answers and protocols." />
      <form className="ask-bar" onSubmit={propose}>
        <input className="input" placeholder="A topic, like “berberine”" aria-label="Topic to research"
          value={topic} onChange={(e) => setTopic(e.target.value)} />
        <button className="btn btn-filled" disabled={!topic.trim()}>Prepare search</button>
      </form>
      <ErrorText error={error || proposals.error} />

      {openBuilds.map((b) => (
        <BuildGroup key={b.build_id} build={b} proposals={all.filter((p) => p.build_id === b.build_id && p.status === "waiting")} />
      ))}

      {(proposals.isPending || waiting.length > 0 || openBuilds.length === 0) && (
        <section className="group">
          <h2 className="group-title">Waiting for your OK</h2>
          {proposals.isPending ? <Working label="Loading" />
            : waiting.length === 0 ? <div className="card card-pad muted">Nothing waiting.</div>
            : <SearchApproval proposals={waiting} />}
        </section>
      )}

      <section className="group">
        <h2 className="group-title">Sent searches: the exact words that left this computer</h2>
        {done.length === 0 ? (
          <div className="card"><EmptyState icon={<Search size={40} />} title="Nothing sent yet">Searches you send, and what they found, are listed here.</EmptyState></div>
        ) : (
          <div className="card list">
            {done.map((p) => {
              const found = Object.values(p.results ?? {}).reduce((n, r) => n + r.titles.length, 0);
              const isOpen = open === p.id;
              return (
                <div key={p.id} className="list-block">
                  <button className="list-row link-row" onClick={() => setOpen(isOpen ? null : p.id)} aria-expanded={isOpen}>
                    <span className="row-main"><span className="query">“{p.query}”</span>
                      <span className="row-sub">Sent {when(p.created_at)} · {found} found</span></span>
                    {isOpen ? <ChevronDown size={18} className="chev" aria-hidden /> : <ChevronRight size={18} className="chev" aria-hidden />}
                  </button>
                  {isOpen && (
                    <div className="results">
                      {Object.entries(p.results ?? {}).map(([source, r]) => (
                        <div key={source}>
                          <b>{source}</b>{" "}
                          {r.status === "ok" ? <span className="muted footnote">{r.titles.length} found</span> : <span className="footnote text-attention">{r.reason}</span>}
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

      {engineSent.length > 0 && (
        <section className="group">
          <h2 className="group-title">Sent by Search and saved pages</h2>
          <div className="card list">
            {engineSent.map((e, i) => (
              <div key={`${e.at}-${i}`} className="list-row">
                <span className="row-main"><span className="query">{e.query ? `“${e.query}”` : e.url}</span>
                  <span className="row-sub">{e.query ? "Searched" : "Page read"} {when(e.at)}{e.provider ? ` · ${e.provider}` : ""}</span></span>
              </div>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
