import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link, Navigate, useLocation, useNavigate, useParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, ArrowUp, BookOpen, ChevronRight, CornerDownRight, BookmarkPlus, Copy, FileText, Globe, PanelLeft, Plus, Printer, ShieldAlert, Square, ThumbsDown } from "lucide-react";
import { api, message, post, put, type Answer, type Chat, type ChatTurn, type ChatWaiting, type Citation, type Correction, type Proposal, type ProtocolSummary, type Status } from "../api";
import { Banner, CitedPlace, ErrorText, EvidenceTag, Field, Passage, Segmented, Sheet, Toast, Working } from "../ui/kit";
import { Markdown } from "../ui/Markdown";
import { plainText, usePrint } from "../ui/Print";
import { greeting } from "../ui/greeting";
import { ChatMenu, RecentsSheet, useChats } from "./Chats";
import { CrawlCard, SaveResult } from "./WebResearch";

// Z Wellness opens on a conversation, as Z Studio does: a greeting with what's changed and what she might do next,
// and the box where she asks. An hour with nothing said and it opens on a new chat; past chats are Recents.
// Conversations are kept by the backend inside the locked patient folder, never in the browser.

const QUIET_MS = 3_600_000;

type Mode = "sources" | "web";

const MODES: { value: Mode; label: string }[] = [
  { value: "sources", label: "Sources only" },
  { value: "web", label: "Search" },
];

const QUESTIONS = [
  "What are chamomile's actions and energetics in Western herbalism?",
  "Which TCM pattern fits fatigue after meals and loose stools?",
  "How would you calm vata-type insomnia in Ayurveda?",
  "Is berberine safe alongside metformin?",
];

type Action = { label: string; to: string };

/** What's changed, in a few plain lines, and the next steps it suggests. Worked out from what's already loaded. */
function useUpdate(status: Status): { lines: string[]; actions: Action[] } {
  const protocols = useQuery({ queryKey: ["protocols"], queryFn: () => api<{ saved: ProtocolSummary[]; drafts: ProtocolSummary[] }>("/protocols") });
  const due = useQuery({ queryKey: ["protocols", "due"], queryFn: () => api<ProtocolSummary[]>("/protocols/refresh/due") });
  const lines: string[] = [];
  const actions: Action[] = [];
  for (const d of protocols.data?.drafts ?? []) {
    lines.push(`The ${d.title.replace(/: Functional Protocol$/, "")} draft is ready to read${d.flagged_claims ? `, with ${d.flagged_claims} ${d.flagged_claims === 1 ? "claim" : "claims"} to check` : ""}.`);
    actions.push({ label: `Read the ${d.title.replace(/: Functional Protocol$/, "")} draft`, to: `/protocols/${d.name}` });
  }
  for (const p of due.data ?? []) {
    lines.push(`${p.title.replace(/: Functional Protocol$/, "")} is due for fresh research.`);
    actions.push({ label: `Refresh ${p.title.replace(/: Functional Protocol$/, "")}`, to: `/protocols/${p.name}` });
  }
  if (status.searches_waiting) {
    lines.push(`${status.searches_waiting} ${status.searches_waiting === 1 ? "search is" : "searches are"} waiting for your OK before anything is sent.`);
    actions.push({ label: "Review searches", to: "/research" });
  }
  if (status.site_index.due && !status.site_index.downloading) {
    lines.push("The holistic site articles are over a month old.");
    actions.push({ label: "Update site articles", to: "/sources" });
  }
  return { lines, actions };
}

/** The question box: grows with what she types; Enter sends, Shift+Enter starts a new line. The switch under it
 * chooses where the answer comes from: her own sources, or a bounded web search that says when it can't settle
 * something. Only in web mode does the question leave this PC, and only the question, not the chat around it. */
function Composer({ onSend, busy, autoFocus, placeholder = "Ask in any tradition", mode, onMode }: {
  onSend: (q: string) => void; busy: boolean; autoFocus?: boolean; placeholder?: string;
  mode: Mode; onMode: (m: Mode) => void;
}) {
  const [text, setText] = useState("");
  const box = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 240)}px`;
  }, [text]);
  const send = (e?: FormEvent) => {
    e?.preventDefault();
    if (!text.trim() || busy) return;
    onSend(text.trim());
    setText("");
  };
  return (
    <form className={mode === "web" ? "composer composer-web" : "composer"} onSubmit={send}>
      <textarea ref={box} className="composer-input" rows={1} placeholder={placeholder} aria-label="Your question" value={text}
        autoFocus={autoFocus} onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } }} />
      <div className="composer-bar">
        <Segmented label="Where the answer comes from" options={MODES} value={mode} onChange={onMode} />
        <span className={mode === "web" ? "composer-hint web" : "composer-hint"}>
          {mode === "web"
            ? <><Globe size={14} aria-hidden /><span>Your sources first, then the web. Leave out names and lab values</span></>
            : <><BookOpen size={14} aria-hidden /><span>Your books and saved pages</span></>}
        </span>
        <button className="composer-send" disabled={!text.trim() || busy} aria-label="Ask" title="Ask"><ArrowUp size={20} /></button>
      </div>
    </form>
  );
}

/** The engine's latest step, while a web search runs. */
function useWebProgress(active: boolean): string {
  const [line, setLine] = useState("");
  useEffect(() => {
    if (!active) { setLine(""); return; }
    let live = true;
    const tick = async () => {
      try {
        const status = await api<{ progress: string }>("/web/status");
        if (live) setLine(status.progress);
      } catch { /* keep the last line */ }
    };
    tick();
    const timer = setInterval(tick, 1500);
    return () => { live = false; clearInterval(timer); };
  }, [active]);
  return line;
}

/** A fresh chat: the greeting, what's changed, suggested next steps, and the box. */
export function Home({ status }: { status: Status }) {
  const location = useLocation();
  const nav = useNavigate();
  const queries = useQueryClient();
  const chats = useChats();
  const { lines, actions } = useUpdate(status);
  const [mode, setMode] = useState<Mode>("sources");
  const [pending, setPending] = useState<{ question: string; since: number; mode: Mode } | null>(null);
  const [error, setError] = useState("");
  const [recents, setRecents] = useState(false);
  const progress = useWebProgress(pending?.mode === "web");
  const fresh = (location.state as { fresh?: boolean } | null)?.fresh;

  // A chat still thinking comes first: the logo and Ask both bring her back to it.
  const active = chats.data?.find((c) => c.working);
  if (!fresh && !pending && active) return <Navigate to={`/chat/${active.id}`} replace />;

  // Coming back within the hour carries on the last chat; after an hour of quiet it's a new one.
  const last = chats.data?.[0];
  if (!fresh && !pending && last && Date.now() - new Date(last.updated_at).getTime() < QUIET_MS) {
    return <Navigate to={`/chat/${last.id}`} replace />;
  }

  const ask = async (question: string) => {
    setPending({ question, since: Date.now(), mode });
    setError("");
    try {
      const chat = await post<Chat>("/chats", { question, mode });
      queries.setQueryData(["chat", chat.id], chat);
      queries.invalidateQueries({ queryKey: ["chats"] });
      nav(`/chat/${chat.id}`, { replace: true });
    } catch (e) { setError(message(e)); setPending(null); }
  };

  if (pending) {
    return (
      <div className="chat-page">
        <div className="chat-col chat-turns">
          <div className="turn">
            <div className="bubble-q">{pending.question}</div>
            <Working label={pending.mode === "web" && progress ? progress : workingLabel(pending.question, pending.mode)} since={pending.since} />
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="chat-page chat-fresh">
      <div className="phone-only chat-bar">
        {(chats.data?.length ?? 0) > 0 && <button className="icon-btn" aria-label="Chats" title="Chats" onClick={() => setRecents(true)}><PanelLeft size={22} /></button>}
      </div>
      <div className="chat-col">
        <div className="hello">
          <img className="hello-leaf" src="./leaf.svg" alt="" width={44} height={44} />
          <h1 className="hello-title">{greeting(status.name, new Date(), true)}</h1>
          {lines.length > 0
            ? <ul className="hello-updates" aria-label="What's new">{lines.map((l) => <li key={l}>{l}</li>)}</ul>
            : <p className="hello-quiet">Nothing is waiting for you. Ask in any tradition: Western herbalism, TCM, Ayurveda or functional medicine.</p>}
        </div>
        <div className="hello-compose">
          <Composer onSend={ask} busy={false} autoFocus placeholder="Ask about an herb or a pattern…" mode={mode} onMode={setMode} />
          <ErrorText error={error} />
        </div>
        <div className="suggestions" aria-label="Suggestions">
          {actions.slice(0, 3).map((a) => <Link key={a.label} className="chip chip-action" to={a.to}><ArrowRight size={16} aria-hidden />{a.label}</Link>)}
          {QUESTIONS.slice(0, actions.length ? 2 : 4).map((q) => <button key={q} className="chip" onClick={() => ask(q)}><CornerDownRight size={16} aria-hidden />{q}</button>)}
        </div>
      </div>
      {recents && <RecentsSheet onClose={() => setRecents(false)} />}
    </div>
  );
}

/** One conversation: its turns, and the box to carry on in it. */
export function ChatPage() {
  const { id = "" } = useParams();
  const nav = useNavigate();
  const queries = useQueryClient();
  // The answer is written on the PC whether or not this page is open, so the page only has to look.
  const chat = useQuery({
    queryKey: ["chat", id], queryFn: () => api<Chat>(`/chats/${id}`),
    refetchInterval: (query) => (query.state.data?.working ? 2000 : false),
  });
  const [mode, setMode] = useState<Mode>("sources");
  const [pending, setPending] = useState<{ question: string; since: number; mode: Mode } | null>(null);
  const [error, setError] = useState("");
  const [recents, setRecents] = useState(false);
  const waiting = chat.data?.pending ?? [];
  const working = chat.data?.working ?? false;
  const progress = useWebProgress(pending?.mode === "web" || waiting.some((w) => w.state === "working" && w.mode === "web"));
  const end = useRef<HTMLDivElement>(null);

  useEffect(() => { setMode("sources"); }, [id]);  // another chat starts on her own sources again
  useEffect(() => { end.current?.scrollIntoView({ block: "end" }); }, [id, chat.data?.turns.length, waiting.length, pending]);
  useEffect(() => { queries.invalidateQueries({ queryKey: ["chats"] }); }, [id, working, queries]);  // Recents' name and dot

  const ask = async (question: string, override?: Mode, approved?: string[]) => {
    const chosen = override ?? mode;
    setPending({ question, since: Date.now(), mode: chosen });
    setMode("sources");  // Search is chosen for one question at a time
    setError("");
    try {
      queries.setQueryData(["chat", id], await post<Chat>(`/chats/${id}/ask`, { question, mode: chosen, approved: approved ?? [] }));
      queries.invalidateQueries({ queryKey: ["chats"] });
    } catch (e) { setError(message(e)); }
    setPending(null);
  };
  const retry = async () => {
    setError("");
    try { queries.setQueryData(["chat", id], await post<Chat>(`/chats/${id}/retry`)); }
    catch (e) { setError(message(e)); }
  };
  const newChat = () => nav("/", { state: { fresh: true } });

  if (chat.isPending) return <div className="chat-page"><div className="chat-col"><Working label="Opening the chat" /></div></div>;
  if (!chat.data) return <div className="page"><ErrorText error={chat.error} /><Link to="/" state={{ fresh: true }}>Start a new chat</Link></div>;
  const c = chat.data;

  return (
    <div className="chat-page">
      <header className="chat-bar">
        <button className="icon-btn phone-only" aria-label="Chats" title="Chats" onClick={() => setRecents(true)}><PanelLeft size={22} /></button>
        <h1 className="chat-title">{c.title}</h1>
        <ChatMenu chat={c} onDeleted={newChat} />
        <button className="icon-btn phone-only" aria-label="New chat" title="New chat" onClick={newChat}><Plus size={22} /></button>
      </header>
      <div className="chat-col chat-turns">
        {c.turns.map((t) => <TurnView key={t.id} turn={t} chatId={id} onSearchWeb={() => ask(t.question, "web")} onSendSearches={(held) => ask(t.question, "web", held)} />)}
        {waiting.map((w) => <WaitingTurn key={w.id} waiting={w} progress={progress} onRetry={retry} />)}
        {pending && (
          <div className="turn">
            <div className="bubble-q">{pending.question}</div>
            <Working label={pending.mode === "web" && progress ? progress : workingLabel(pending.question, pending.mode)} since={pending.since} />
          </div>
        )}
        <ErrorText error={error} />
        <div ref={end} className="chat-end" />
      </div>
      <div className="chat-compose"><div className="chat-col"><Composer onSend={ask} busy={!!pending || working} placeholder="Ask a follow-up" mode={mode} onMode={setMode} /></div></div>
      {recents && <RecentsSheet onClose={() => setRecents(false)} />}
    </div>
  );
}

/** A question without its answer yet: still being written, or stopped, with a way to try again. */
function WaitingTurn({ waiting, progress, onRetry }: { waiting: ChatWaiting; progress: string; onRetry: () => void }) {
  return (
    <div className="turn">
      <div className="bubble-q">{waiting.question}</div>
      {waiting.state === "working"
        ? (
          <div className="working-row">
            <Working label={waiting.mode === "web" && progress ? progress : workingLabel(waiting.question, waiting.mode)} since={new Date(waiting.created_at).getTime()} />
            {waiting.mode === "web" && <button className="btn btn-plain btn-small" onClick={() => { post("/web/cancel").catch(() => undefined); }}><Square size={14} aria-hidden /> Stop</button>}
          </div>
        )
        : (
          <div className="chat-stopped">
            <p>{waiting.state === "interrupted" ? "This answer stopped when the app restarted." : waiting.error || "That didn't work."}</p>
            <button className="btn btn-tinted btn-small" onClick={onRetry}>Try again</button>
          </div>
        )}
    </div>
  );
}

/** Two passages from the same page are one source, listed once with both numbers. */
/** A citation mark's jump: the numbered source, brought into view and marked. */
export function showSource(key: string) {
  const row = document.querySelector<HTMLElement>(`[data-cite~="${key}"]`);
  if (!row) return;
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  row.scrollIntoView({ behavior: reduce ? "auto" : "smooth", block: "center" });
  row.focus({ preventScroll: true });
}

export function sameSourceOnce(citations: Citation[]): { numbers: number[]; c: Citation; excerpts: (string | undefined)[] }[] {
  const seen = new Map<string, { numbers: number[]; c: Citation; excerpts: (string | undefined)[] }>();
  for (const c of citations) {
    const key = `${c.title}|${c.url}|${c.page}`;
    const found = seen.get(key);
    if (found) { found.numbers.push(c.number); found.excerpts.push(c.excerpt); }
    else seen.set(key, { numbers: [c.number], c, excerpts: [c.excerpt] });
  }
  return [...seen.values()];
}

function TurnView({ turn, chatId, onSearchWeb, onSendSearches }: {
  turn: ChatTurn; chatId: string; onSearchWeb?: () => void; onSendSearches?: (held: string[]) => void;
}) {
  const queries = useQueryClient();
  const [correcting, setCorrecting] = useState(false);
  const [expanding, setExpanding] = useState(false);
  const [expandSince, setExpandSince] = useState<number>();
  const [expandError, setExpandError] = useState("");
  const [handout, setHandout] = useState(false);
  const [draft, setDraft] = useState("");
  const [note, setNote] = useState("");
  const [actionError, setActionError] = useState("");
  const printer = usePrint();
  const answer: Answer = turn.answer;
  const fullText = answer.safety_note ? `${answer.answer}\n\n**Safety and evidence**\n${answer.safety_note}` : answer.answer;

  const copy = async () => {
    setActionError("");
    try { await navigator.clipboard.writeText(plainText(fullText)); setNote("Copied"); }
    catch { setActionError("Your browser wouldn't copy that. Select the text and copy it instead."); }
  };
  const saveDraft = async () => {
    setActionError("");
    try { setDraft((await post<ProtocolSummary>(`/chats/${chatId}/turns/${turn.id}/draft`)).name); }
    catch (e) { setActionError(message(e)); }
  };

  const expand = async () => {
    setExpanding(true); setExpandError(""); setExpandSince(Date.now());
    try {
      const updated = await post<Chat>(`/chats/${chatId}/turns/${turn.id}/expand`);
      queries.setQueryData(["chat", chatId], updated);
    } catch (e) { setExpandError(message(e)); }
    setExpanding(false); setExpandSince(undefined);
  };
  return (
    <div className="turn">
      <div className="bubble-q">{turn.question}</div>
      <article className="answer">
        {answer.mode === "web" && (
          <div className="answer-origin">
            <Globe size={14} aria-hidden />
            <span>{answer.web?.queries.length ? "Web search" : "From your sources"}</span>
            {answer.web && (
              <span className="muted">
                {answer.web.queries.length
                  ? `· ${answer.web.queries.length} ${answer.web.queries.length === 1 ? "search" : "searches"} · ${answer.web.rounds === 1 ? "one round" : `${answer.web.rounds} rounds`}`
                  : "· no query sent"}
              </span>
            )}
          </div>
        )}
        {answer.notice
          ? <Banner tone="attention">{answer.notice}</Banner>
          : !answer.covered && <Banner tone="attention">Your library doesn't cover this. This is a general answer, not checked against your sources.</Banner>}
        <Markdown text={answer.answer} onCite={(n) => showSource(`${turn.id}-${n}`)} />
        {answer.web_save && <div className="web-saved"><SaveResult page={answer.web_save} /></div>}
        {answer.crawl_id && <CrawlCard id={answer.crawl_id} />}
        {answer.safety_note && (
          <aside className="aside">
            <div className="aside-title"><ShieldAlert size={16} aria-hidden />Safety and evidence</div>
            <Markdown text={answer.safety_note} onCite={(n) => showSource(`${turn.id}-${n}`)} />
          </aside>
        )}
        {answer.mode === "web" && answer.web_expanded && (
          <section className="whole-protocol">
            <div className="whole-protocol-head"><BookOpen size={17} aria-hidden />The whole protocol</div>
            <Markdown text={answer.web_expanded} onCite={(n) => showSource(`${turn.id}-${n}`)} />
          </section>
        )}
        {answer.mode === "web" && !answer.web_expanded && (answer.web?.expandable || answer.citations.length > 0) && (
          <div className="show-more-wrap">
            <button className="show-more" onClick={expand} disabled={expanding}>
              <span className="row-icon"><BookOpen size={18} aria-hidden /></span>
              <span className="show-more-text">
                <span className="show-more-title">{expanding ? "Writing more…" : "Show me more"}</span>
                <span className="show-more-note">A longer, sectioned protocol from the same sources. About 600–900 words; it can take a minute.</span>
              </span>
              <ChevronRight size={18} className="chev" aria-hidden />
            </button>
          </div>
        )}
        {expanding && <Working label="Writing more from your sources" since={expandSince} />}
        <ErrorText error={expandError} />
        {answer.mode === "web" && !answer.web_expanded && answer.web?.settled && answer.web.missing && (
          <p className="footnote muted">Still open: {answer.web.missing}</p>
        )}
        {answer.mode === "web" && answer.web?.confirm && answer.web.confirm.length > 0 && (
          // Nothing has left this PC. She reads the exact searches, and only her tap sends them.
          <Banner tone="attention">
            The exact searches:
            <ul>{answer.web.confirm.map((q) => <li key={q}>{q}</li>)}</ul>
            {onSendSearches && (
              <button className="btn btn-tinted btn-small" onClick={() => onSendSearches(answer.web?.confirm ?? [])}>
                <Globe size={14} aria-hidden /> Send these searches
              </button>
            )}
          </Banner>
        )}
        {answer.mode === "web" && answer.web && !answer.web.confirm?.length && (
          answer.web.queries.length
            ? (
              <details className="web-searches">
                <summary>Searches sent</summary>
                <ul>{answer.web.queries.map((q) => <li key={q}>{q}</li>)}</ul>
              </details>
            )
            : <p className="footnote muted">{answer.citations.length > 0 && answer.citations.every((c) => c.evidence.startsWith("Starter reference")) ? "Answered from your dose reference; no search was sent." : "Answered from your sources; no search was sent."}</p>
        )}
        {answer.citations.length > 0 && (
          <section className="sources">
            <h3>Sources</h3>
            <ol>
              {sameSourceOnce(answer.citations).map(({ numbers, c, excerpts }) => (
                <li key={numbers.join("-")} tabIndex={-1} data-cite={numbers.map((n) => `${turn.id}-${n}`).join(" ")}>
                  <span className="source-num">{numbers.map((n) => <span key={n} className="source-n">{n}</span>)}</span>
                  <span>
                    {c.url ? <a href={c.url} target="_blank" rel="noopener noreferrer">{c.title}</a> : c.title}
                    <CitedPlace page={c.page} section={c.section} title={c.title} />
                    <Passage texts={excerpts} />
                  </span>
                  <EvidenceTag label={c.evidence} />
                </li>
              ))}
            </ol>
          </section>
        )}
        {answer.uncited && <p className="footnote muted">This answer didn't cite a source, so treat it as general.</p>}
        {answer.dose_checks && answer.dose_checks.length > 0 && (
          // Code marks a dose it can't trace; it never changes the answer. She decides.
          <Banner tone="attention">
            Check {answer.dose_checks.length === 1 ? "this dose" : "these doses"} before using {answer.dose_checks.length === 1 ? "it" : "them"}:
            {answer.dose_checks.map((d) => (
              <div key={`${d.dose}-${d.problem}`}>
                <strong>{d.dose}</strong>: {d.problem === "uncited" ? "no source is cited for it." : "it isn't in the source cited for it."}
              </div>
            ))}
          </Banner>
        )}
        {answer.corrections && answer.corrections.length > 0 ? (
          // Search never sees her corrections, so beside a Search answer they are shown for her to check it against.
          <Banner tone={answer.mode === "web" ? "attention" : "info"}>
            {answer.mode === "web"
              ? `Search doesn't use your corrections. Check this answer against ${answer.corrections.length === 1 ? "this one" : "these"}:`
              : `Used your ${answer.corrections.length === 1 ? "correction" : "corrections"}:`}
            {answer.corrections.map((c) => <div key={c.id}>“{c.correct}”</div>)}
          </Banner>
        ) : answer.corrections_applied.length > 0 && (
          <p className="footnote muted">Used {answer.corrections_applied.length} of your corrections.</p>
        )}
        <div className="turn-actions">
          {answer.suggested_search && <SuggestSearch words={answer.suggested_search} />}
          {!answer.covered && answer.mode !== "web" && onSearchWeb && (
            <button className="btn btn-tinted" onClick={onSearchWeb}><Globe size={16} aria-hidden /> Search wider for this</button>
          )}
          {!answer.web_save && !answer.crawl_id && !answer.web_error && (
            <>
              <button className="btn btn-quiet" onClick={copy}><Copy size={16} aria-hidden /> Copy</button>
              <button className="btn btn-quiet" onClick={() => printer.print(fullText)}><Printer size={16} aria-hidden /> Print</button>
              <button className="btn btn-quiet" onClick={() => setHandout(true)}><FileText size={16} aria-hidden /> Client handout</button>
              <button className="btn btn-quiet" onClick={saveDraft} disabled={!!draft}><BookmarkPlus size={16} aria-hidden /> Save as draft protocol</button>
              <button className="btn btn-quiet" onClick={() => setCorrecting(true)}><ThumbsDown size={16} aria-hidden /> Something's wrong</button>
            </>
          )}
        </div>
        {draft && <p className="footnote muted">Saved as a draft. <Link to={`/protocols/${draft}`}>Read it</Link>; it joins your library only if you keep it.</p>}
        <ErrorText error={actionError} />
      </article>
      {printer.sheet}
      {note && <Toast onDone={() => setNote("")}>{note}</Toast>}
      {handout && <HandoutSheet chatId={chatId} turn={turn} onClose={() => setHandout(false)} />}
      {correcting && <CorrectSheet topic={turn.question} onClose={() => setCorrecting(false)} />}
    </div>
  );
}

/** A page her client can take home: written once on this PC, kept with the answer, printed from here. */
function HandoutSheet({ chatId, turn, onClose }: { chatId: string; turn: ChatTurn; onClose: () => void }) {
  const queries = useQueryClient();
  const [text, setText] = useState(turn.answer.handout ?? "");
  const [since] = useState(Date.now());
  const [error, setError] = useState("");
  const printer = usePrint();
  const started = useRef(false);
  useEffect(() => {
    if (text || started.current) return;
    started.current = true;
    post<Chat>(`/chats/${chatId}/turns/${turn.id}/handout`)
      .then((chat) => {
        queries.setQueryData(["chat", chatId], chat);
        setText(chat.turns.find((t) => t.id === turn.id)?.answer.handout ?? "");
      })
      .catch((e) => setError(message(e)));
  }, [chatId, turn.id, text, queries]);
  return (
    <Sheet title="Client handout" onClose={onClose} wide cancelLabel="Close"
      action={text ? <button className="btn btn-plain strong" onClick={() => printer.print(text)}>Print</button> : undefined}>
      {text ? <Markdown text={text} /> : !error && <Working label="Writing it in plain language" since={since} />}
      <ErrorText error={error} />
      {printer.sheet}
    </Sheet>
  );
}

function SuggestSearch({ words }: { words: string }) {
  const [proposal, setProposal] = useState<Proposal | null>(null);
  const [error, setError] = useState("");
  if (proposal) {
    return <Link className="btn btn-tinted" to="/research">Review the search before it's sent</Link>;
  }
  return (
    <>
      <button className="btn btn-tinted" onClick={async () => {
        try { setProposal(await post<Proposal>("/research/proposals", { query: words })); } catch (e) { setError(message(e)); }
      }}>Research “{words}”</button>
      {error && <ErrorText error={error} />}
    </>
  );
}

export function CorrectSheet({ topic, protocol, onClose }: { topic: string; protocol?: string; onClose: () => void }) {
  const [wrong, setWrong] = useState("");
  const [correct, setCorrect] = useState("");
  const [state, setState] = useState<"idle" | "saving" | "saved">("idle");
  const [error, setError] = useState("");
  // A correction that says much the same thing is shown before saving, so she can change that one instead.
  const [typed, setTyped] = useState("");
  useEffect(() => { const t = setTimeout(() => setTyped(correct.trim()), 400); return () => clearTimeout(t); }, [correct]);
  const similar = useQuery({
    queryKey: ["corrections", "similar", typed], enabled: typed.split(/\s+/).length >= 3,
    queryFn: () => api<Correction[]>(`/corrections/similar?text=${encodeURIComponent(typed)}`),
  });
  const [replaced, setReplaced] = useState(false);
  const replace = async (existing: Correction) => {
    setState("saving");
    try {
      await put(`/corrections/${existing.id}`, { correct: correct.trim(), ...(wrong.trim() ? { wrong: wrong.trim() } : {}) });
      setReplaced(true);
      setState("saved");
    } catch (e) { setError(message(e)); setState("idle"); }
  };
  const save = async () => {
    setState("saving");
    try {
      await post("/corrections", { correct: correct.trim(), wrong: wrong.trim(), topic, protocol: protocol ?? null });
      setState("saved");
    } catch (e) { setError(message(e)); setState("idle"); }
  };
  return (
    <Sheet title="Teach a correction" onClose={onClose} cancelLabel={state === "saved" ? "Close" : "Cancel"}
      action={state !== "saved" && <button className="btn btn-filled btn-small" disabled={!correct.trim() || state === "saving"} onClick={save}>Remember</button>}>
      {state === "saved" ? (
        <Banner tone="ok">{replaced
          ? "Updated your earlier correction with this wording. It outranks every other source from now on."
          : `Remembered. It outranks every other source from now on${protocol ? ", and the protocol is marked for an update" : ""}.`} You'll find it under Your corrections, in Library or Settings.</Banner>
      ) : (
        <>
          <Field label="What's right">
            <textarea className="input" rows={3} value={correct} onChange={(e) => setCorrect(e.target.value)} />
          </Field>
          {!!similar.data?.length && (
            <Banner tone="info" action={
              <button className="btn btn-tinted btn-small" disabled={!correct.trim() || state === "saving"} onClick={() => replace(similar.data[0])}>
                Use this wording for that one instead
              </button>}>
              You already have {similar.data.length === 1 ? "a similar correction" : "similar corrections"}: {similar.data.slice(0, 2).map((c) => `“${c.correct}”`).join(" and ")}. You can put this wording in its place, or remember this one as well.
            </Banner>
          )}
          <Field label="What was wrong" hint="Optional. A few words is enough.">
            <textarea className="input" rows={2} value={wrong} onChange={(e) => setWrong(e.target.value)} />
          </Field>
          <ErrorText error={error} />
        </>
      )}
    </Sheet>
  );
}

/** What the wait is for: a pasted link is being saved, a web question is being searched, anything else is being
 * answered from her shelves. */
function workingLabel(question: string, mode: Mode = "sources"): string {
  if (mode === "web") return "Searching";
  return /https?:\/\//i.test(question) ? "Reading and saving the page" : "Reading your sources";
}
