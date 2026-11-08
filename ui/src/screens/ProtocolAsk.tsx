import { useState, type FormEvent } from "react";
import { ArrowUp, ShieldAlert } from "lucide-react";
import { message, post, type Answer } from "../api";
import { ErrorText, Working } from "../ui/kit";
import { Markdown } from "../ui/Markdown";

type Turn = { question: string; answer: Answer };

/** Each citation mark jumps to that source in the article's own list, which is numbered the same way. */
function showArticleSource(n: number) {
  const row = document.getElementById(`source-${n}`);
  if (!row) return;
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  row.scrollIntoView({ behavior: reduce ? "auto" : "smooth", block: "center" });
  row.classList.add("source-flash");
  window.setTimeout(() => row.classList.remove("source-flash"), 1600);
}

/** Questions about this protocol, answered from its own points and sources. They stay on this page only. */
export function ProtocolAsk({ name, title }: { name: string; title: string }) {
  const [turns, setTurns] = useState<Turn[]>([]);
  const [question, setQuestion] = useState("");
  const [since, setSince] = useState<number>();
  const [pending, setPending] = useState("");
  const [error, setError] = useState("");

  const ask = async (e: FormEvent) => {
    e.preventDefault();
    const q = question.trim();
    if (!q) return;
    setError(""); setPending(q); setQuestion(""); setSince(Date.now());
    try {
      const history = turns.map((t) => ({ question: t.question, answer: t.answer.answer }));
      const answer = await post<Answer>(`/protocols/${name}/ask`, { question: q, history });
      setTurns((ts) => [...ts, { question: q, answer }]);
    } catch (err) { setError(message(err)); setQuestion(q); }
    setPending(""); setSince(undefined);
  };

  return (
    <section className="group protocol-ask" aria-labelledby="protocol-ask-title">
      <div className="group-head"><h2 id="protocol-ask-title" className="group-title">Ask about this protocol</h2></div>
      {turns.map((t, i) => (
        <div key={i} className="turn">
          <div className="bubble-q">{t.question}</div>
          <article className="answer">
            <Markdown text={t.answer.answer} onCite={showArticleSource} />
            {t.answer.safety_note && (
              <aside className="aside">
                <div className="aside-title"><ShieldAlert size={16} aria-hidden />Safety and evidence</div>
                <Markdown text={t.answer.safety_note} onCite={showArticleSource} />
              </aside>
            )}
          </article>
        </div>
      ))}
      {pending && <div className="turn"><div className="bubble-q">{pending}</div><Working label="Reading the protocol" since={since} /></div>}
      <form className="composer protocol-ask-box" onSubmit={ask}>
        <input className="composer-input" value={question} onChange={(e) => setQuestion(e.target.value)} disabled={!!pending}
          placeholder={`Ask about ${title}: “why this herb?”, “make it simpler for a client”`} aria-label="Question about this protocol" />
        <button className="composer-send" disabled={!question.trim() || !!pending} aria-label="Ask" title="Ask"><ArrowUp size={20} /></button>
      </form>
      <p className="group-foot">Answers come from this protocol and its sources; the numbers jump to its source list.</p>
      <ErrorText error={error} />
    </section>
  );
}
