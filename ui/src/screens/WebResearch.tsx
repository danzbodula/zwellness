import { useEffect, useState, type FormEvent } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Globe, Link as LinkIcon } from "lucide-react";
import { api, message, post, waitForJob, type Job } from "../api";
import { Markdown } from "../ui/Markdown";
import { Banner, CategoryTag, ErrorText, EvidenceTag, Group, PageHead, Segmented, StatusLabel, Working } from "../ui/kit";

type Labeled = { title: string; url: string; site: string; category: string; evidence: string };
export type SavedPage = Labeled & { shelf: string; status: string; chunks: number; chars: number; via: string };
type WebAnswer = { question: string; answer: string; queries: string[]; elapsed: number; sources: Labeled[] };
type Depth = "quick" | "standard" | "deep";

const DEPTHS: { value: Depth; label: string }[] = [
  { value: "quick", label: "Quick" }, { value: "standard", label: "Standard" }, { value: "deep", label: "Deep" },
];
const SAVED_WORDS: Record<string, string> = { indexed: "Saved", replaced: "Updated", "already saved": "Already saved" };

/** Shows the engine's latest step while a web job runs. */
function useProgress() {
  const [line, setLine] = useState("");
  const tick = async () => {
    try { setLine((await api<{ progress: string }>("/web/status")).progress); } catch { /* keep the last line */ }
  };
  return { line, tick, clear: () => setLine("") };
}

export type Crawl = {
  id: string; url: string; latest: number; started_at?: string; state: "reading" | "saving" | "done" | "stopped" | "failed";
  total: number; words: number; via: string[]; truncated: boolean; error: string; current: string;
  saved: number; already: number; failed: number; done: number;
  posts: { title: string; date: string; url: string; words: number; status: string; shelf: string; error?: string; topic?: string; site?: string }[];
  kind?: "build"; searching?: string; topics?: string[];
};

const POST_TONE: Record<string, "ok" | "progress" | "failed" | "neutral"> = {
  saved: "ok", "already saved": "ok", saving: "progress", failed: "failed", waiting: "neutral",
};
const POST_WORDS: Record<string, string> = { saved: "Saved", "already saved": "Already saved", saving: "Saving", failed: "Couldn't save", waiting: "Waiting" };

/** A blog being gone through: what was found, what's been saved so far, and a Stop button while it runs. */
export function CrawlCard({ id }: { id: string }) {
  const queries = useQueryClient();
  const [crawl, setCrawl] = useState<Crawl>();
  const [error, setError] = useState("");
  const [stopping, setStopping] = useState(false);
  const running = !crawl || crawl.state === "reading" || crawl.state === "saving";

  useEffect(() => {
    let live = true;
    let timer: ReturnType<typeof setTimeout>;
    const load = async () => {
      try {
        const next = await api<Crawl>(`/web/crawls/${id}`);
        if (!live) return;
        setCrawl(next); setError("");
        if (next.state === "reading" || next.state === "saving") timer = setTimeout(load, 1500);
        else { queries.invalidateQueries({ queryKey: ["books"] }); queries.invalidateQueries({ queryKey: ["status"] }); }
      } catch (e) { if (live) { setError(message(e)); timer = setTimeout(load, 4000); } }
    };
    load();
    return () => { live = false; clearTimeout(timer); };
  }, [id, queries]);

  const stop = async () => {
    setStopping(true);
    try { setCrawl(await post<Crawl>(`/web/crawls/${id}/stop`)); } catch (e) { setError(message(e)); }
  };

  if (!crawl) return error ? <ErrorText error={error} /> : <Working label="Opening the blog" />;
  const build = crawl.kind === "build";
  const host = build ? "" : new URL(crawl.url).hostname.replace(/^www\./, "");
  return (
    <div className="crawl">
      {crawl.state === "reading" && <Working label={build ? `Finding articles on ${crawl.searching || "your topics"}` : `Reading the archive at ${host}`} since={Date.parse(crawl.started_at ?? "") || undefined} />}
      {crawl.state === "failed" && <Banner tone="failed">{crawl.error}</Banner>}
      {crawl.state !== "reading" && crawl.state !== "failed" && crawl.total === 0 && (
        <Banner tone="info">{build ? "No new articles from holistic sites were found for these topics." : "No posts were found at that address."}</Banner>
      )}
      {crawl.total > 0 && (
        <>
          <p className="crawl-head">
            {build
              ? `${crawl.total} ${crawl.total === 1 ? "article" : "articles"} from holistic sites · ${crawl.topics?.length ?? 0} topics`
              : `${crawl.total} ${crawl.total === 1 ? "post" : "posts"} · ${crawl.words.toLocaleString()} words · read via ${crawl.via.join(", ") || "the site"}`}
          </p>
          {crawl.state === "saving" && (
            <Working label={`Saving ${Math.min(crawl.done + 1, crawl.total)} of ${crawl.total}${crawl.current ? `: ${crawl.current}` : ""}`} />
          )}
          {crawl.state === "done" && (
            <Banner tone="ok">
              {crawl.saved} saved{crawl.already ? `, ${crawl.already} already in your library` : ""}{crawl.failed ? `, ${crawl.failed} couldn't be saved` : ""}.
            </Banner>
          )}
          {crawl.state === "stopped" && (
            <Banner tone="info">Stopped after {crawl.done} of {crawl.total}.{crawl.error ? ` ${crawl.error}` : ""}</Banner>
          )}
          {crawl.truncated && <p className="footnote muted">Showing the first {crawl.total} posts.</p>}
          <div className="card list crawl-list">
            {crawl.posts.map((p) => (
              <div key={p.url} className="list-row">
                <span className="row-main">
                  <a href={p.url} target="_blank" rel="noreferrer noopener">{p.title}</a>
                  <span className="row-sub">{(build ? [p.topic, p.site, p.shelf] : [p.date, `${p.words.toLocaleString()} words`, p.shelf]).filter(Boolean).join(" · ")}</span>
                </span>
                <StatusLabel tone={POST_TONE[p.status] ?? "neutral"}>{p.error ?? POST_WORDS[p.status] ?? p.status}</StatusLabel>
              </div>
            ))}
          </div>
        </>
      )}
      {running && (
        <div className="row-actions"><button className="btn btn-plain btn-small" disabled={stopping} onClick={stop}>{stopping ? "Stopping" : "Stop"}</button></div>
      )}
      <ErrorText error={error} />
    </div>
  );
}

/** Build the library from her topic list: web search, holistic sites only, each article saved and shelved. */
function BuildLibrary() {
  const plan = useQuery({ queryKey: ["library-topics"], queryFn: () => api<{ topics: string[]; per_topic: number }>("/web/topics") });
  const [crawlId, setCrawlId] = useState<string>();
  const [error, setError] = useState("");
  const start = async () => {
    setError("");
    try { setCrawlId((await post<Crawl>("/web/build", {})).id); } catch (err) { setError(message(err)); }
  };
  const topics = plan.data?.topics ?? [];
  return (
    <section className="group">
      <div className="group-head"><h2 className="group-title">Build the library</h2></div>
      <div className="card card-pad build-plan">
        <p className="build-topics">{topics.length ? topics.join(" · ") : "No topics yet."}</p>
        <div className="row-actions">
          <button className="btn btn-filled" disabled={!topics.length || !!crawlId} onClick={start}>Build the library</button>
        </div>
      </div>
      <p className="group-foot">For each topic, it searches the web and saves up to {plan.data?.per_topic ?? 3} articles, only from the holistic sites in your site list. Your topic list is in config\library_topics.toml on the PC.</p>
      <ErrorText error={error || plan.error} />
      {crawlId && <CrawlCard key={crawlId} id={crawlId} />}
    </section>
  );
}

/** Go through a blog: every post is read, shelved and saved, one at a time, with progress as it goes. */
function SaveBlog() {
  const [url, setUrl] = useState("");
  const [newest, setNewest] = useState("");
  const [crawlId, setCrawlId] = useState<string>();
  const [error, setError] = useState("");
  const start = async (e: FormEvent) => {
    e.preventDefault();
    setError("");
    try {
      const crawl = await post<Crawl>("/web/crawls", { url: url.trim(), latest: Number(newest) || 0 });
      setCrawlId(crawl.id);
    } catch (err) { setError(message(err)); }
  };
  return (
    <section className="group">
      <div className="group-head"><h2 className="group-title">Save a whole blog</h2></div>
      <form className="ask-bar" onSubmit={start}>
        <input className="input" type="url" inputMode="url" placeholder="The site, its blog page, or one post" aria-label="Blog address"
          value={url} onChange={(e) => setUrl(e.target.value)} />
        <input className="input input-narrow" inputMode="numeric" placeholder="All" aria-label="Newest posts only (blank for all)"
          value={newest} onChange={(e) => setNewest(e.target.value.replace(/\D/g, ""))} />
        <button className="btn btn-filled" disabled={!url.trim()}>Go through</button>
      </form>
      <p className="group-foot">Each post is saved to your library and put on the shelf that fits it. Leave the number blank for every post, or give how many of the newest to save.</p>
      <ErrorText error={error} />
      {crawlId && <CrawlCard key={crawlId} id={crawlId} />}
    </section>
  );
}

export function SaveResult({ page }: { page: SavedPage }) {
  return (
    <div className="card list">
      <div className="list-row">
        <span className="row-main">
          <span>{page.title}</span>
          <span className="row-sub"><a href={page.url} target="_blank" rel="noreferrer noopener">{page.site}</a></span>
        </span>
        <StatusLabel tone="ok">{SAVED_WORDS[page.status] ?? page.status}</StatusLabel>
      </div>
      <div className="list-row"><span className="row-main">Shelf</span><span className="row-value">{page.shelf}</span></div>
      <div className="list-row"><span className="row-main">Kind of source</span><EvidenceTag label={page.evidence} /></div>
    </div>
  );
}

/** Paste a link: the page is read, put on a shelf, labeled from the site list, and added to her library. */
function SavePage() {
  const queries = useQueryClient();
  const progress = useProgress();
  const [url, setUrl] = useState("");
  const [since, setSince] = useState<number>();
  const [saved, setSaved] = useState<SavedPage>();
  const [error, setError] = useState("");

  const save = async (e: FormEvent) => {
    e.preventDefault();
    setError(""); setSaved(undefined); setSince(Date.now()); progress.clear();
    try {
      setSaved(await waitForJob<SavedPage>(await post<Job>("/web/pages", { url: url.trim() }), progress.tick));
      setUrl("");
      queries.invalidateQueries({ queryKey: ["books"] });
      queries.invalidateQueries({ queryKey: ["status"] });
    } catch (err) { setError(message(err)); }
    setSince(undefined);
  };

  return (
    <section className="group">
      <div className="group-head"><h2 className="group-title">Save a web page</h2></div>
      <form className="ask-bar" onSubmit={save}>
        <input className="input" type="url" inputMode="url" placeholder="https://…" aria-label="Web address to save"
          value={url} onChange={(e) => setUrl(e.target.value)} disabled={since !== undefined} />
        <button className="btn btn-filled" disabled={!url.trim() || since !== undefined}>Save page</button>
      </form>
      <p className="group-foot">The page is read, put on the shelf that fits it, and added to your library. Its kind of source comes from your site list.</p>
      {since !== undefined && <Working label={progress.line || "Reading the page"} since={since} />}
      {saved && <SaveResult page={saved} />}
      <ErrorText error={error} />
    </section>
  );
}

/** A question the web-search engine researches on its own, answered with numbered sources she can open. */
function AskTheWeb() {
  const progress = useProgress();
  const [question, setQuestion] = useState("");
  const [depth, setDepth] = useState<Depth>("standard");
  const [since, setSince] = useState<number>();
  const [answer, setAnswer] = useState<WebAnswer>();
  const [error, setError] = useState("");
  const [savedUrls, setSavedUrls] = useState<Record<string, string>>({});

  const ask = async (e: FormEvent) => {
    e.preventDefault();
    setError(""); setAnswer(undefined); setSince(Date.now()); progress.clear();
    try {
      setAnswer(await waitForJob<WebAnswer>(await post<Job>("/web/ask", { question: question.trim(), depth }), progress.tick));
    } catch (err) { setError(message(err)); }
    setSince(undefined);
  };
  const stop = async () => { try { await post("/web/cancel"); } catch (err) { setError(message(err)); } };
  const saveSource = async (url: string) => {
    setSavedUrls((s) => ({ ...s, [url]: "saving" }));
    try {
      const page = await waitForJob<SavedPage>(await post<Job>("/web/pages", { url }));
      setSavedUrls((s) => ({ ...s, [url]: `On ${page.shelf}` }));
    } catch (err) { setSavedUrls((s) => ({ ...s, [url]: message(err) })); }
  };

  return (
    <section className="group">
      <div className="group-head"><h2 className="group-title">Ask the web</h2></div>
      <form className="ask-bar" onSubmit={ask}>
        <input className="input" placeholder="A question, like “what lowers ferritin besides blood loss?”" aria-label="Question for the web"
          value={question} onChange={(e) => setQuestion(e.target.value)} disabled={since !== undefined} />
        <button className="btn btn-filled" disabled={!question.trim() || since !== undefined}>Ask</button>
      </form>
      <Segmented label="How thorough" options={DEPTHS} value={depth} onChange={setDepth} />
      <p className="group-foot">Only the words you type here are used. The search never sees your notes, labs, chats or corrections.</p>
      {since !== undefined && (
        <div className="row-actions">
          <Working label={progress.line || "Searching the web"} since={since} />
          <button className="btn btn-plain btn-small" onClick={stop}>Stop</button>
        </div>
      )}
      <ErrorText error={error} />
      {answer && (
        <>
          <article className="answer"><Markdown text={answer.answer} /></article>
          <Group title="Sources" icons>
            {answer.sources.map((s, i) => (
              <div key={s.url} className="list-row">
                <span className="row-icon">{i + 1}</span>
                <span className="row-main">
                  <a href={s.url} target="_blank" rel="noreferrer noopener">{s.title || s.site}</a>
                  <span className="row-sub">{s.site} <CategoryTag category={s.category} /></span>
                </span>
                {savedUrls[s.url] === "saving" ? <StatusLabel tone="progress">Saving</StatusLabel>
                  : savedUrls[s.url] ? <StatusLabel tone="ok">{savedUrls[s.url]}</StatusLabel>
                  : <button className="btn btn-tinted btn-small" onClick={() => saveSource(s.url)}>Save</button>}
              </div>
            ))}
          </Group>
        </>
      )}
    </section>
  );
}

export function WebResearch({ engine }: { engine: string }) {
  return (
    <div className="page">
      <PageHead title="Web research" back={{ to: "/library", label: "Library" }}
        sub="Save an article to your library, or ask a question the web search researches for you." />
      {engine !== "ready" && (
        <Banner tone="attention">The web search engine isn't set up on this computer, so these won't work yet.</Banner>
      )}
      <SavePage />
      <SaveBlog />
      <BuildLibrary />
      <AskTheWeb />
      <p className="footnote muted"><Globe size={14} aria-hidden /> <LinkIcon size={14} aria-hidden /> Every answer links to the pages it used, so you can check them.</p>
    </div>
  );
}
