import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link, Navigate, useLocation, useNavigate, useParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowUp, PanelLeft, Plus, ShieldAlert, ThumbsDown } from "lucide-react";
import { api, message, post, put, type Answer, type Chat, type ChatTurn, type Citation, type Correction, type Proposal, type ProtocolSummary, type Status } from "../api";
import { Banner, ErrorText, EvidenceTag, Field, Sheet, Working } from "../ui/kit";
import { Markdown } from "../ui/Markdown";
import { ChatMenu, RecentsSheet, useChats } from "./Chats";

// Z Wellness opens on a conversation, as Z Studio does: a greeting with what's changed and what she might do next,
// and the box where she asks. An hour with nothing said and it opens on a new chat; past chats are Recents.
// Conversations are kept by the backend inside the locked patient folder, never in the browser.

const QUIET_MS = 3_600_000;

const QUESTIONS = [
  "What are chamomile's actions and energetics in Western herbalism?",
  "Which TCM pattern fits fatigue after meals and loose stools?",
  "How would you calm vata-type insomnia in Ayurveda?",
  "Is berberine safe alongside metformin?",
];

function greeting(now = new Date()): string {
  const h = now.getHours();
  if (h >= 5 && h < 12) return "Good morning";
  if (h >= 12 && h < 17) return "Good afternoon";
  if (h >= 17 && h < 22) return "Good evening";
  return "Working late";
}

type Action = { label: string; to: string };

/** What's changed, in a few plain lines, and the next steps it suggests. Worked out from what's already loaded. */
function useUpdate(status: Status): { lines: string[]; actions: Action[] } {
  const protocols = useQuery({ queryKey: ["protocols"], queryFn: () => api<{ saved: ProtocolSummary[]; drafts: ProtocolSummary[] }>("/protocols") });
  const due = useQuery({ queryKey: ["protocols", "due"], queryFn: () => api<ProtocolSummary[]>("/protocols/refresh/due") });
  const lines: string[] = [];
  const actions: Action[] = [];
  const notes = status.notes.transcribed ?? 0;
  if (notes) {
    lines.push(notes === 1 ? "A scanned note is ready to check against its scan." : `${notes} scanned notes are ready to check against their scans.`);
    actions.push({ label: notes === 1 ? "Check the note" : "Check the notes", to: "/notes" });
  }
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
  if (status.notes.failed) lines.push(`${status.notes.failed} ${status.notes.failed === 1 ? "scan" : "scans"} couldn't be read.`);
  if (status.site_index.due && !status.site_index.downloading) {
    lines.push("The holistic site articles are over a month old.");
    actions.push({ label: "Update site articles", to: "/sources" });
  }
  return { lines, actions };
}

/** The question box: grows with what she types; Enter sends, Shift+Enter starts a new line. */
function Composer({ onSend, busy, autoFocus, placeholder = "Ask in any tradition" }: { onSend: (q: string) => void; busy: boolean; autoFocus?: boolean; placeholder?: string }) {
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
    <form className="composer" onSubmit={send}>
      <textarea ref={box} className="composer-input" rows={1} placeholder={placeholder} aria-label="Your question" value={text}
        autoFocus={autoFocus} onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } }} />
      <button className="composer-send" disabled={!text.trim() || busy} aria-label="Ask" title="Ask"><ArrowUp size={20} /></button>
    </form>
  );
}

/** A fresh chat: the greeting, what's changed, suggested next steps, and the box. */
export function Home({ status }: { status: Status }) {
  const location = useLocation();
  const nav = useNavigate();
  const queries = useQueryClient();
  const chats = useChats();
  const { lines, actions } = useUpdate(status);
  const [pending, setPending] = useState<{ question: string; since: number } | null>(null);
  const [error, setError] = useState("");
  const [recents, setRecents] = useState(false);
  const fresh = (location.state as { fresh?: boolean } | null)?.fresh;

  // Coming back within the hour carries on the last chat; after an hour of quiet it's a new one.
  const last = chats.data?.[0];
  if (!fresh && !pending && last && Date.now() - new Date(last.updated_at).getTime() < QUIET_MS) {
    return <Navigate to={`/chat/${last.id}`} replace />;
  }

  const ask = async (question: string) => {
    setPending({ question, since: Date.now() });
    setError("");
    try {
      const chat = await post<Chat>("/chats", { question });
      queries.setQueryData(["chat", chat.id], chat);
      queries.invalidateQueries({ queryKey: ["chats"] });
      nav(`/chat/${chat.id}`, { replace: true });
    } catch (e) { setError(message(e)); setPending(null); }
  };

  if (pending) {
    return (
      <div className="chat-page">
        <div className="chat-col chat-turns">
          <div className="turn"><div className="bubble-q">{pending.question}</div><Working label="Reading your sources" since={pending.since} /></div>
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
          <img src="./leaf.svg" alt="" width={36} height={36} />
          <h1 className="hello-title">{greeting()}</h1>
          {lines.length > 0
            ? <ul className="hello-updates" aria-label="What's new">{lines.map((l) => <li key={l}>{l}</li>)}</ul>
            : <p className="hello-quiet">Nothing is waiting for you. Ask in any tradition: Western herbalism, TCM, Ayurveda or functional medicine.</p>}
        </div>
        <div className="hello-compose">
          <Composer onSend={ask} busy={false} autoFocus placeholder="Ask about an herb or a pattern…" />
          <ErrorText error={error} />
        </div>
        <div className="suggestions" aria-label="Suggestions">
          {actions.slice(0, 3).map((a) => <Link key={a.label} className="chip chip-action" to={a.to}>{a.label}</Link>)}
          {QUESTIONS.slice(0, actions.length ? 2 : 4).map((q) => <button key={q} className="chip" onClick={() => ask(q)}>{q}</button>)}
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
  const chat = useQuery({ queryKey: ["chat", id], queryFn: () => api<Chat>(`/chats/${id}`) });
  const [pending, setPending] = useState<{ question: string; since: number } | null>(null);
  const [error, setError] = useState("");
  const [recents, setRecents] = useState(false);
  const end = useRef<HTMLDivElement>(null);

  useEffect(() => { end.current?.scrollIntoView({ block: "end" }); }, [id, chat.data?.turns.length, pending]);

  const ask = async (question: string) => {
    setPending({ question, since: Date.now() });
    setError("");
    try {
      queries.setQueryData(["chat", id], await post<Chat>(`/chats/${id}/ask`, { question }));
      queries.invalidateQueries({ queryKey: ["chats"] });
    } catch (e) { setError(message(e)); }
    setPending(null);
  };
  const newChat = () => nav("/", { state: { fresh: true } });

  if (chat.isPending) return <div className="chat-page"><div className="chat-col"><Working label="Opening the chat" /></div></div>;
  if (chat.isError || !chat.data) return <div className="page"><ErrorText error={chat.error} /><Link to="/" state={{ fresh: true }}>Start a new chat</Link></div>;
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
        {c.turns.map((t) => <TurnView key={t.id} turn={t} />)}
        {pending && <div className="turn"><div className="bubble-q">{pending.question}</div><Working label="Reading your sources" since={pending.since} /></div>}
        <ErrorText error={error} />
        <div ref={end} className="chat-end" />
      </div>
      <div className="chat-compose"><div className="chat-col"><Composer onSend={ask} busy={!!pending} placeholder="Ask a follow-up" /></div></div>
      {recents && <RecentsSheet onClose={() => setRecents(false)} />}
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

export function sameSourceOnce(citations: Citation[]): { numbers: number[]; c: Citation }[] {
  const seen = new Map<string, { numbers: number[]; c: Citation }>();
  for (const c of citations) {
    const key = `${c.title}|${c.url}|${c.page}`;
    const found = seen.get(key);
    if (found) found.numbers.push(c.number);
    else seen.set(key, { numbers: [c.number], c });
  }
  return [...seen.values()];
}

function TurnView({ turn }: { turn: ChatTurn }) {
  const [correcting, setCorrecting] = useState(false);
  const answer: Answer = turn.answer;
  return (
    <div className="turn">
      <div className="bubble-q">{turn.question}</div>
      <article className="answer">
        {!answer.covered && <Banner tone="attention">{answer.notice || "Your library doesn't cover this. This is a general answer, not checked against your sources."}</Banner>}
        <Markdown text={answer.answer} onCite={(n) => showSource(`${turn.id}-${n}`)} />
        {answer.safety_note && (
          <aside className="aside">
            <div className="aside-title"><ShieldAlert size={16} aria-hidden />Safety and evidence</div>
            <Markdown text={answer.safety_note} onCite={(n) => showSource(`${turn.id}-${n}`)} />
          </aside>
        )}
        {answer.citations.length > 0 && (
          <section className="sources">
            <h3>Sources</h3>
            <ol>
              {sameSourceOnce(answer.citations).map(({ numbers, c }) => (
                <li key={numbers.join("-")} tabIndex={-1} data-cite={numbers.map((n) => `${turn.id}-${n}`).join(" ")}>
                  <span className="source-num">{numbers.join(", ")}</span>
                  <span>
                    {c.url ? <a href={c.url} target="_blank" rel="noopener noreferrer">{c.title}</a> : c.title}
                    {c.page && <span className="muted">, p. {c.page}</span>}
                  </span>
                  <EvidenceTag label={c.evidence} />
                </li>
              ))}
            </ol>
          </section>
        )}
        {answer.uncited && <p className="footnote muted">This answer didn't cite a source, so treat it as general.</p>}
        {answer.corrections_applied.length > 0 && (
          <p className="footnote muted">Used {answer.corrections_applied.length} of your corrections.</p>
        )}
        <div className="turn-actions">
          {answer.suggested_search && <SuggestSearch words={answer.suggested_search} />}
          <button className="btn btn-plain" onClick={() => setCorrecting(true)}><ThumbsDown size={16} aria-hidden /> Something's wrong</button>
        </div>
      </article>
      {correcting && <CorrectSheet topic={turn.question} onClose={() => setCorrecting(false)} />}
    </div>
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
