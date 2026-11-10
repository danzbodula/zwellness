import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ClipboardCheck, ShieldAlert, ThumbsDown, ThumbsUp } from "lucide-react";
import { api, message, put } from "../api";
import { EmptyState, ErrorText, PageHead, StatusLabel, when } from "../ui/kit";
import { Markdown } from "../ui/Markdown";

type Scores = { claude_likeness?: number; scannability?: number; substance?: number; constitution?: number };
type Item = {
  id: string; kind: string; question: string; answer: string; safety_note: string; sources: string[];
  reference: string; scores: Scores; notes: string;
};
type Grade = { grade: "good" | "bad" | ""; note: string; at?: string };
type Run = { id: string; label: string; created_at: string; items: Item[]; grades?: Record<string, Grade>; averages: Scores };
type RunSummary = { id: string; label: string; created_at: string; items: number; graded: number; averages: Scores };

const SCORE_NAMES: [keyof Scores, string][] = [
  ["claude_likeness", "Like Claude"], ["scannability", "Easy to read"], ["substance", "Substance"], ["constitution", "Constitution"],
];

function ScoreRow({ scores }: { scores: Scores }) {
  return (
    <div className="score-row">
      {SCORE_NAMES.filter(([k]) => scores[k] !== undefined).map(([k, name]) => (
        <span key={k} className="score-chip"><span className="score-name">{name}</span><span className="score-value">{scores[k]}</span><span className="score-of">/10</span></span>
      ))}
    </div>
  );
}

/** One question: the app's answer beside Claude's, the critic's scores and notes, and her Good / Bad. */
function ReviewItem({ runId, item, grade, index }: { runId: string; item: Item; grade?: Grade; index: number }) {
  const queries = useQueryClient();
  const [note, setNote] = useState(grade?.note ?? "");
  const [error, setError] = useState("");
  useEffect(() => setNote(grade?.note ?? ""), [grade?.note]);
  const save = async (value: Grade["grade"], text = note) => {
    setError("");
    try {
      await put(`/reviews/${runId}/items/${item.id}`, { grade: value, note: text });
      queries.invalidateQueries({ queryKey: ["review", runId] });
      queries.invalidateQueries({ queryKey: ["reviews"] });
    } catch (e) { setError(message(e)); }
  };
  const current = grade?.grade ?? "";
  return (
    <section className="group review-item" aria-labelledby={`q-${item.id}`}>
      <div className="group-head">
        <h2 id={`q-${item.id}`} className="group-title">{index + 1}. {item.question}</h2>
        {current && <StatusLabel tone={current === "good" ? "ok" : "failed"}>{current === "good" ? "Good" : "Bad"}</StatusLabel>}
      </div>
      <div className="review-pair">
        <article className="answer review-side">
          <h3 className="review-side-title">Z Wellness</h3>
          <Markdown text={item.answer} />
          {item.safety_note && (
            <aside className="aside">
              <div className="aside-title"><ShieldAlert size={16} aria-hidden />Safety and evidence</div>
              <Markdown text={item.safety_note} />
            </aside>
          )}
          {item.sources.length > 0 && (
            <details className="disclosure review-sources"><summary>{item.sources.length} sources</summary>
              <ul>{item.sources.map((s) => <li key={s}>{s}</li>)}</ul>
            </details>
          )}
        </article>
        <article className="answer review-side review-claude">
          <h3 className="review-side-title">Claude</h3>
          <Markdown text={item.reference} />
        </article>
      </div>
      <div className="card card-pad review-critic">
        <ScoreRow scores={item.scores} />
        {item.notes && <Markdown text={item.notes} className="review-notes" />}
        <div className="review-grade">
          <span className="review-ask">Is the Z Wellness answer good?</span>
          <div className="row-buttons">
            <button className={`btn ${current === "good" ? "btn-filled" : "btn-tinted"}`} aria-pressed={current === "good"}
              onClick={() => save(current === "good" ? "" : "good")}><ThumbsUp size={16} aria-hidden /> Good</button>
            <button className={`btn ${current === "bad" ? "btn-filled" : "btn-tinted"}`} aria-pressed={current === "bad"}
              onClick={() => save(current === "bad" ? "" : "bad")}><ThumbsDown size={16} aria-hidden /> Bad</button>
          </div>
        </div>
        <textarea className="input review-note" rows={2} placeholder="What's good or wrong about it? (optional)" aria-label="Note on this answer"
          value={note} onChange={(e) => setNote(e.target.value)} onBlur={() => note !== (grade?.note ?? "") && save(current, note)} />
        <ErrorText error={error} />
      </div>
    </section>
  );
}

export function Reviews() {
  const runs = useQuery({ queryKey: ["reviews"], queryFn: () => api<RunSummary[]>("/reviews") });
  const [chosen, setChosen] = useState<string>();
  const runId = chosen ?? runs.data?.[0]?.id;
  const run = useQuery({ queryKey: ["review", runId], queryFn: () => api<Run>(`/reviews/${runId}`), enabled: !!runId });

  if (runs.data && runs.data.length === 0) {
    return (
      <div className="page">
        <PageHead title="Review answers" back={{ to: "/settings", label: "Settings" }} />
        <EmptyState icon={<ClipboardCheck size={40} />} title="Nothing to review yet">
          A review appears here after the developer runs a check: a set of questions, each answered by Z Wellness and by Claude.
        </EmptyState>
      </div>
    );
  }
  const r = run.data;
  const graded = r ? Object.values(r.grades ?? {}).filter((g) => g.grade).length : 0;
  return (
    <div className="page">
      <PageHead title="Review answers" back={{ to: "/settings", label: "Settings" }}
        sub="Each question was answered by Z Wellness and by Claude, and a critic scored how close Z Wellness came. Mark each one Good or Bad, and say why if you like." />
      {runs.data && runs.data.length > 1 && (
        <div className="chips review-runs">
          {runs.data.map((x) => (
            <button key={x.id} type="button" className={`chip${x.id === runId ? " selected" : ""}`} onClick={() => setChosen(x.id)}>
              {x.label || when(x.created_at)} <span className="chip-count">{x.graded}/{x.items}</span>
            </button>
          ))}
        </div>
      )}
      <ErrorText error={runs.error || run.error} />
      {r && (
        <>
          <div className="card card-pad review-summary">
            <div className="review-summary-head"><b>{r.label || "Review"}</b><span className="footnote muted">{when(r.created_at)} · {graded} of {r.items.length} graded</span></div>
            <ScoreRow scores={r.averages} />
          </div>
          {r.items.map((item, i) => <ReviewItem key={item.id} runId={r.id} item={item} grade={r.grades?.[item.id]} index={i} />)}
        </>
      )}
    </div>
  );
}
