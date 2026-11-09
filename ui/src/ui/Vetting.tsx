import { useState } from "react";
import { ChevronRight, ShieldCheck } from "lucide-react";
import { message, post, type Chat, type Vetting, type VettedStatement } from "../api";
import { useQueryClient } from "@tanstack/react-query";
import { ErrorText, StatusLabel, Working } from "./kit";

// The cross-vetted rating (D32). The summary stays one line; opening it shows every statement and each source's own result.

const RATING: Record<VettedStatement["rating"], { word: string; tone: "ok" | "neutral" | "attention" }> = {
  cross_vetted: { word: "Cross-vetted", tone: "ok" },
  corroborated: { word: "Corroborated", tone: "neutral" },
  single_source: { word: "Single source", tone: "neutral" },
  disputed: { word: "Disputed", tone: "attention" },
  not_confirmed: { word: "Not confirmed", tone: "attention" },
  not_vetted: { word: "Not vetted", tone: "neutral" },
};

const VERDICT: Record<string, string> = {
  supports: "Supports this",
  contradicts: "Disagrees",
  unrelated: "Doesn't address this",
  unclear: "Couldn't be read",
  dose_missing: "This dose isn't in it",
};

function plural(n: number, one: string, many = `${one}s`) { return `${n} ${n === 1 ? one : many}`; }

/** What the rating found, in a sentence: the strong count first, then anything she should look at. */
function summaryLine(v: Vetting): string {
  const s = v.summary;
  const checked = (v.statements ?? []).filter((r) => r.rating !== "not_vetted").length;
  if (!s || checked === 0) return "No sourced statements to check";
  const parts = [`${s.cross_vetted} of ${plural(checked, "statement")} cross-vetted`];
  if (s.disputed) parts.push(`${s.disputed} disputed`);
  if (s.not_confirmed) parts.push(`${s.not_confirmed} not confirmed`);
  return parts.join(" · ");
}

function StatementRow({ row }: { row: VettedStatement }) {
  const rating = RATING[row.rating];
  return (
    <li className="vet-row">
      <div className="vet-head">
        <StatusLabel tone={rating.tone}>{rating.word}</StatusLabel>
        {row.dose && <span className="footnote muted">Dose</span>}
        {row.sources.length > 0 && <span className="footnote muted">{plural(row.independent, "independent source")}, {row.reliable} reliable</span>}
      </div>
      <p className="vet-text">{row.text}</p>
      {row.sources.length > 0 && (
        <ul className="vet-sources">
          {row.sources.map((s, i) => (
            <li key={`${s.title}-${i}`}>
              <span className="vet-source-name">{s.url ? <a href={s.url} target="_blank" rel="noopener noreferrer">{s.title}</a> : s.title}</span>
              <span className={s.verdict === "contradicts" ? "vet-verdict text-attention" : "vet-verdict"}>
                {s.counted ? VERDICT[s.verdict] ?? s.verdict : `${VERDICT[s.verdict] ?? s.verdict} · contested, not counted`}
              </span>
              {s.quote && <q className="vet-quote">{s.quote}</q>}
            </li>
          ))}
        </ul>
      )}
    </li>
  );
}

export function VettingCard({ vetting, chatId, turnId }: { vetting: Vetting; chatId: string; turnId: string }) {
  const queries = useQueryClient();
  const [error, setError] = useState("");
  const run = async () => {
    setError("");
    try { queries.setQueryData(["chat", chatId], await post<Chat>(`/chats/${chatId}/turns/${turnId}/vet`)); }
    catch (e) { setError(message(e)); }
  };

  if (vetting.state === "working") return <Working label="Checking each source" />;
  if (vetting.state !== "done") {
    return (
      <div className="chat-stopped">
        <p>The source check didn't finish.</p>
        <button className="btn btn-tinted btn-small" onClick={run}>Check sources</button>
        <ErrorText error={error} />
      </div>
    );
  }
  return (
    <details className="disclosure vetting">
      <summary className="vet-summary">
        <ShieldCheck size={16} aria-hidden className="vet-icon" />
        <span>{summaryLine(vetting)}</span>
        <ChevronRight size={16} className="chev" aria-hidden />
      </summary>
      <ul className="vet-list">{(vetting.statements ?? []).map((r, i) => <StatementRow key={i} row={r} />)}</ul>
      <p className="footnote muted">Each source was read on its own against each statement. Agreement between independent sources is corroboration, not proof.</p>
    </details>
  );
}
