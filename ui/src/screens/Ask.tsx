import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useLocation } from "react-router-dom";
import { MessageCircle, ThumbsDown } from "lucide-react";
import { message, post, type Answer, type Proposal } from "../api";
import { Banner, EmptyState, ErrorText, Field, PageHead, Sheet, Working } from "../ui/kit";
import { Markdown } from "../ui/Markdown";

type Turn = { question: string; answer?: Answer; error?: string; started: number };

// The conversation lives only in this page's memory. Questions can mention patients, so nothing is stored in the browser.
export function Ask() {
  const location = useLocation();
  const [turns, setTurns] = useState<Turn[]>([]);
  const [question, setQuestion] = useState("");
  const busy = turns.some((t) => !t.answer && !t.error);
  const end = useRef<HTMLDivElement>(null);
  const asked = useRef(false);

  const ask = async (q: string) => {
    const started = Date.now();
    setTurns((all) => [...all, { question: q, started }]);
    setQuestion("");
    try {
      const answer = await post<Answer>("/ask", { question: q });
      setTurns((all) => all.map((t) => (t.started === started ? { ...t, answer } : t)));
    } catch (e) {
      setTurns((all) => all.map((t) => (t.started === started ? { ...t, error: message(e) } : t)));
    }
  };

  useEffect(() => {
    const q = (location.state as { question?: string } | null)?.question;
    if (q && !asked.current) { asked.current = true; ask(q); }
  }, [location.state]);
  useEffect(() => { end.current?.scrollIntoView({ behavior: "smooth", block: "end" }); }, [turns]);

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (question.trim() && !busy) ask(question.trim());
  };

  return (
    <div className="page page-chat">
      <PageHead title="Ask" sub="Answers come from your books, saved pages and protocols, with sources." />
      <div className="chat">
        {turns.length === 0 && (
          <EmptyState icon={<MessageCircle size={44} />} title="Ask anything holistic">
            Name the framework if it matters: TCM, Ayurveda, Western herbalism, functional medicine.
          </EmptyState>
        )}
        {turns.map((t) => <TurnView key={t.started} turn={t} />)}
        <div ref={end} />
      </div>
      <form className="ask-bar ask-bar-bottom" onSubmit={submit}>
        <textarea className="input" rows={2} placeholder="Ask a question…" aria-label="Your question" value={question}
          onChange={(e) => setQuestion(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); submit(e); } }} />
        <button className="btn btn-primary" disabled={!question.trim() || busy}>Ask</button>
      </form>
    </div>
  );
}

function TurnView({ turn }: { turn: Turn }) {
  const [correcting, setCorrecting] = useState(false);
  const { answer } = turn;
  return (
    <div className="turn">
      <div className="bubble-q">{turn.question}</div>
      {!answer && !turn.error && <Working label="Reading your sources and thinking" since={turn.started} />}
      {turn.error && <ErrorText error={turn.error} />}
      {answer && (
        <div className="bubble-a">
          {!answer.covered && <Banner tone="attention">{answer.notice || "Your sources don't cover this. Here's a general answer."}</Banner>}
          <Markdown text={answer.answer} />
          {answer.safety_note && (
            <div className="safety"><b>Safety and evidence</b><Markdown text={answer.safety_note} /></div>
          )}
          {answer.citations.length > 0 && (
            <ol className="citations">
              {answer.citations.map((c) => (
                <li key={c.number} value={c.number}>
                  {c.url ? <a href={c.url} target="_blank" rel="noopener noreferrer">{c.title}</a> : <span>{c.title}</span>}
                  {c.page && <span className="muted">, p. {c.page}</span>}
                  {c.evidence && <span className="evidence">{c.evidence}</span>}
                </li>
              ))}
            </ol>
          )}
          {answer.uncited && <p className="muted small">This answer didn't cite a source, so treat it as general.</p>}
          {answer.corrections_applied.length > 0 && (
            <p className="muted small">Used {answer.corrections_applied.length} of your corrections.</p>
          )}
          <div className="turn-actions">
            {answer.suggested_search && <SuggestSearch words={answer.suggested_search} />}
            <button className="btn btn-plain" onClick={() => setCorrecting(true)}><ThumbsDown size={15} /> Something's wrong</button>
          </div>
        </div>
      )}
      {correcting && answer && <CorrectSheet topic={turn.question} onClose={() => setCorrecting(false)} />}
    </div>
  );
}

function SuggestSearch({ words }: { words: string }) {
  const [proposal, setProposal] = useState<Proposal | null>(null);
  const [error, setError] = useState("");
  if (proposal) {
    return <Link className="btn btn-tinted" to="/research">Waiting for your OK in Research</Link>;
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
  const save = async () => {
    setState("saving");
    try {
      await post("/corrections", { correct, wrong, topic, protocol: protocol ?? null });
      setState("saved");
    } catch (e) { setError(message(e)); setState("idle"); }
  };
  return (
    <Sheet title="Teach a correction" onClose={onClose}
      footer={state === "saved"
        ? <button className="btn btn-primary" onClick={onClose}>Done</button>
        : <><button className="btn btn-plain" onClick={onClose}>Cancel</button>
          <button className="btn btn-primary" disabled={!correct.trim() || state === "saving"} onClick={save}>Remember this</button></>}>
      {state === "saved" ? (
        <Banner tone="ok">Remembered. It outranks every other source from now on{protocol ? ", and the protocol is marked for an update" : ""}.</Banner>
      ) : (
        <>
          <Field label="What was wrong" hint="Optional. A few words is enough.">
            <textarea className="input" rows={2} value={wrong} onChange={(e) => setWrong(e.target.value)} />
          </Field>
          <Field label="What's right">
            <textarea className="input" rows={3} value={correct} onChange={(e) => setCorrect(e.target.value)} />
          </Field>
          <ErrorText error={error} />
        </>
      )}
    </Sheet>
  );
}
