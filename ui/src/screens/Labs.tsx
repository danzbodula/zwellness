import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronRight, FlaskConical, Plus, ShieldAlert, ThumbsDown, X } from "lucide-react";
import { api, message, post, put, readFile, waitForJob, type Job, type LabListItem, type LabRecord, type LabValue } from "../api";
import { Banner, CitedPlace, EmptyState, ErrorText, EvidenceTag, Field, PageHead, Passage, Sheet, StatusLabel, Working, when, type Tone } from "../ui/kit";
import { Markdown } from "../ui/Markdown";
import { CorrectSheet, sameSourceOnce, showSource } from "./Ask";
import { flagText } from "./ProtocolArticle";

const STATUS: Record<string, [Tone, string]> = {
  extracted: ["attention", "Check the values"],
  reviewed: ["ok", "Values checked"],
  interpreted: ["ok", "Read holistically"],
};
/** A panel's "What's going on" line, trimmed to fit a row. */
function firstLine(text: string): string {
  const line = text.split(/\n|\. /)[0].trim();
  return line.length > 70 ? `${line.slice(0, 68)}…` : line;
}

const labStatus = (s: string) => { const [tone, label] = STATUS[s] ?? ["neutral", s]; return <StatusLabel tone={tone}>{label}</StatusLabel>; };

export function Labs() {
  const labs = useQuery({ queryKey: ["labs"], queryFn: () => api<LabListItem[]>("/labs") });
  const [adding, setAdding] = useState(false);
  const all = (labs.data ?? []).slice().sort((a, b) => b.created_at.localeCompare(a.created_at));
  const toCheck = all.filter((l) => l.status === "extracted");
  const read = all.filter((l) => l.status !== "extracted");
  const rows = (items: LabListItem[]) => (
    <div className="card list">
      {items.map((l) => (
        <Link key={l.id} to={`/labs/${l.id}`} className="list-row link-row">
          <span className="row-main"><span className="row-title">{[l.client, l.context && firstLine(l.context)].filter(Boolean).join(" · ") || "Lab panel"}</span>
            <span className="row-sub">Added {when(l.created_at)}</span></span>
          {labStatus(l.status)}
          <ChevronRight size={18} className="chev" aria-hidden />
        </Link>
      ))}
    </div>
  );
  return (
    <div className="page">
      <PageHead title="Labs" sub="Paste a lab report. You check every value before anything is read holistically."
        actions={<button className="btn btn-filled" onClick={() => setAdding(true)}><Plus size={18} aria-hidden /> Add labs</button>} />
      <ErrorText error={labs.error} />
      {labs.isPending ? <Working label="Loading labs" /> : all.length === 0 ? (
        <EmptyState icon={<FlaskConical size={40} />} title="No labs yet"
          action={<button className="btn btn-filled" onClick={() => setAdding(true)}>Add labs</button>}>
          Paste a lab report to read it holistically.
        </EmptyState>
      ) : (
        <>
          {toCheck.length > 0 && <section className="group"><h2 className="group-title">Values to check</h2>{rows(toCheck)}</section>}
          {read.length > 0 && <section className="group"><h2 className="group-title">Checked</h2>{rows(read)}</section>}
        </>
      )}
      {adding && <AddLabs onClose={() => setAdding(false)} />}
    </div>
  );
}

function AddLabs({ onClose }: { onClose: () => void }) {
  const nav = useNavigate();
  const queries = useQueryClient();
  const [text, setText] = useState("");
  const [context, setContext] = useState("");
  const [client, setClient] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [since, setSince] = useState<number>();
  const [error, setError] = useState("");
  const submit = async () => {
    setSince(Date.now()); setError("");
    try {
      const job = file
        ? await post<Job>("/labs/upload", { filename: file.name, data: await readFile(file), context, client })
        : await post<Job>("/labs", { text, context, client });
      const record = await waitForJob<LabRecord>(job);
      queries.invalidateQueries({ queryKey: ["labs"] });
      queries.invalidateQueries({ queryKey: ["status"] });
      nav(`/labs/${record.id}`);
    } catch (e) { setError(message(e)); setSince(undefined); }
  };
  return (
    <Sheet title="Add labs" onClose={onClose} wide
      action={<button className="btn btn-filled btn-small" disabled={(!text.trim() && !file) || since !== undefined} onClick={submit}>{since !== undefined ? "Reading…" : "Read values"}</button>}>
      {since !== undefined && <Working label="Reading the values" since={since} />}
      <Field label="Client" hint="A name or initials, so you can find these labs again. It stays on this computer.">
        <input className="input" value={client} onChange={(e) => setClient(e.target.value)} />
      </Field>
      <Field label="Lab report" hint="A PDF of the report (one with selectable text), or paste the results below.">
        <input className="input" type="file" accept=".pdf,.txt,application/pdf,text/plain" aria-label="Choose a lab report"
          onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
      </Field>
      {!file && (
        <Field label="Or paste the results">
          <textarea className="input" rows={8} value={text} onChange={(e) => setText(e.target.value)} />
        </Field>
      )}
      <Field label="What's going on" hint="Optional: symptoms or goals.">
        <textarea className="input" rows={3} value={context} onChange={(e) => setContext(e.target.value)} />
      </Field>
      <ErrorText error={error} />
    </Sheet>
  );
}

const POSITION: Record<string, [Tone, string]> = { "in range": ["ok", "In range"], low: ["failed", "Low"], high: ["failed", "High"] };

const TONE_COLOR: Record<Tone, string> = {
  ok: "var(--status-ok)", attention: "var(--status-attention)", failed: "var(--status-failed)", progress: "var(--label-3)", neutral: "var(--label-3)",
};

/** Out of the lab's range is red; inside it but outside her functional range is amber; inside both is teal. Worked
 * out by the backend, in code. */
function reading(v: LabValue): [Tone, string] {
  if (v.position === "low" || v.position === "high") return POSITION[v.position];
  if (v.functional === "below optimal") return ["attention", "Below optimal"];
  if (v.functional === "above optimal") return ["attention", "Above optimal"];
  if (v.functional === "optimal") return ["ok", "Optimal"];
  return POSITION[v.position] ?? ["neutral", v.position || "No range to compare"];
}

const numbers = (range: string | undefined) => {
  const m = /(-?[\d.]+)\s*[-–]\s*(-?[\d.]+)/.exec(range ?? "");
  return m ? [parseFloat(m[1]), parseFloat(m[2])] as const : null;
};

/** Where a value sits: the lab's range as a quiet band, her functional range as the teal band, drawn only when the
 * numbers are plain. */
function RangeBar({ v, tone }: { v: LabValue; tone: Tone }) {
  const ref = numbers(v.reference_range);
  const optimal = numbers(v.functional_range);
  const value = parseFloat(v.value);
  if (!ref || Number.isNaN(value) || !(ref[1] > ref[0])) return null;
  const lo = Math.min(ref[0], optimal?.[0] ?? ref[0]), hi = Math.max(ref[1], optimal?.[1] ?? ref[1]);
  const span = hi - lo;
  const min = lo - span * 0.25, max = hi + span * 0.25;
  const pos = (x: number) => Math.min(100, Math.max(0, ((x - min) / (max - min)) * 100));
  return (
    <div className={`bar${optimal ? " has-optimal" : ""}`} aria-hidden>
      <div className="band" style={{ left: `${pos(ref[0])}%`, width: `${pos(ref[1]) - pos(ref[0])}%` }} />
      {optimal && <div className="band-optimal" style={{ left: `${pos(optimal[0])}%`, width: `${Math.max(2, pos(optimal[1]) - pos(optimal[0]))}%` }} />}
      <div className="mark" style={{ left: `calc(${pos(value)}% - 2px)`, background: TONE_COLOR[tone] }} />
    </div>
  );
}

export function LabDetail() {
  const { id = "" } = useParams();
  const queries = useQueryClient();
  const lab = useQuery({ queryKey: ["lab", id], queryFn: () => api<LabRecord>(`/labs/${id}`) });
  const [values, setValues] = useState<LabValue[]>([]);
  const [busy, setBusy] = useState("");
  const [since, setSince] = useState<number>();
  const [error, setError] = useState("");
  const [correcting, setCorrecting] = useState(false);

  useEffect(() => { if (lab.data) setValues(lab.data.values); }, [lab.data?.id, lab.data?.status]);

  const run = async (label: string, work: () => Promise<unknown>) => {
    setBusy(label); setSince(Date.now()); setError("");
    try { await work(); queries.invalidateQueries({ queryKey: ["lab", id] }); queries.invalidateQueries({ queryKey: ["labs"] }); }
    catch (e) { setError(message(e)); }
    setBusy("");
  };

  if (lab.isPending) return <div className="page"><Working label="Opening the labs" /></div>;
  if (lab.isError || !lab.data) return <div className="page"><ErrorText error={lab.error} /></div>;
  const r = lab.data;
  const editable = r.status === "extracted";
  const missing = values.filter((v) => !v.in_source).length;
  const edit = (i: number, key: keyof LabValue, val: string) => setValues((all) => all.map((v, n) => (n === i ? { ...v, [key]: val } : v)));
  const addRow = () => setValues((all) => [...all, { name: "", value: "", unit: "", reference_range: "", position: "", in_source: true }]);
  const removeRow = (i: number) => setValues((all) => all.filter((_, n) => n !== i));
  const cell = (i: number, key: keyof LabValue, label: string, mono = false) =>
    editable
      ? <input className={`input input-cell ${mono ? "mono" : ""}`} value={String(values[i][key] ?? "")} onChange={(e) => edit(i, key, e.target.value)} aria-label={label} />
      : <span className={mono ? "mono" : ""}>{String(values[i][key] ?? "")}</span>;

  return (
    <div className="page page-wide">
      <PageHead title={r.client ? `Labs for ${r.client}` : "Lab panel"} back={{ to: "/labs", label: "Labs" }}
        sub={<>{labStatus(r.status)} <span className="muted">· added {when(r.created_at)}</span>{r.client && <> · {r.client}</>}</>} />
      {r.context && <p className="muted">{r.context}</p>}
      {editable && (r.unread_lines?.length ?? 0) > 0 && (
        <Banner tone="attention">
          {r.unread_lines!.length === 1 ? "One line of the report has a number that wasn't read as a value." : `${r.unread_lines!.length} lines of the report have numbers that weren't read as values.`} Add any that are results:
          <ul>{r.unread_lines!.map((line, i) => <li key={i} className="mono">{line}</li>)}</ul>
        </Banner>
      )}
      {missing > 0 && <Banner tone="failed">{missing} {missing > 1 ? "values weren't" : "value wasn't"} found in the report. Check {missing > 1 ? "them" : "it"} against the original.</Banner>}

      <section className="group">
        <h2 className="group-title">{editable ? "Check each value against the report" : "Values"}</h2>
        <div className="card">
          <table className="lab-table">
            <thead><tr><th>Test</th><th>Value</th><th>Unit</th><th>Reference range</th><th className="where">Where it sits</th>{editable && <th><span className="visually-hidden">Remove</span></th>}</tr></thead>
            <tbody>
              {values.map((v, i) => {
                const [tone, label] = reading(v);
                return (
                  <tr key={i} className={v.in_source ? "" : "row-flagged"}>
                    <td>{cell(i, "name", "Test")}</td>
                    <td>{cell(i, "value", `${v.name} value`, true)}</td>
                    <td>{cell(i, "unit", `${v.name} unit`)}</td>
                    <td>{cell(i, "reference_range", `${v.name} reference range`, true)}</td>
                    <td className="where"><div className="where-cell"><RangeBar v={v} tone={tone} />
                      <span><StatusLabel tone={tone}>{label}</StatusLabel>{!v.in_source && <span className="status status-failed"> · {v.misplaced ? "not beside this marker in the report" : "not in the report"}</span>}</span>
                      {v.functional_range && <span className="footnote muted">Your optimal range: {v.functional_range.replace("-", "–")}</span>}</div></td>
                    {editable && <td><button className="icon-btn" aria-label={`Remove ${v.name || "this row"}`} title="Remove this row" onClick={() => removeRow(i)}><X size={18} /></button></td>}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        {editable && <div><button className="btn btn-plain" onClick={addRow}><Plus size={16} aria-hidden /> Add a value it missed</button></div>}
        {editable && <p className="group-foot">Fix anything that doesn't match the report, then confirm. Where a value sits is worked out again from what you confirm.</p>}
        {values.some((v) => v.functional_range) && (
          <p className="group-foot">Optimal ranges are starter functional-medicine values, not from your books. Check them against the references you trust, and have them changed to yours.</p>
        )}
      </section>

      <div className="row-actions">
        {editable && <button className="btn btn-filled" disabled={!!busy} onClick={() => run("Saving", () => put(`/labs/${r.id}/values`, { values }))}>These values are right</button>}
        {!editable && <button className="btn btn-filled" disabled={!!busy}
          onClick={() => run("Reading the labs holistically", async () => waitForJob(await post<Job>(`/labs/${r.id}/interpret`)))}>
          {r.interpretation ? "Read again" : "Read holistically"}</button>}
      </div>
      {busy && <Working label={busy} since={since} />}
      <ErrorText error={error} />

      {r.interpretation && (
        <section className="group">
          <h2 className="group-title">Holistic reading</h2>
          <article className="answer lab-reading">
            {r.notice && <Banner tone="attention">{r.notice}</Banner>}
            {r.corrections && r.corrections.length > 0 && (
              <Banner tone="info">
                {`Used your ${r.corrections.length === 1 ? "correction" : "corrections"}:`}
                {r.corrections.map((c) => <div key={c.id}>“{c.correct}”</div>)}
              </Banner>
            )}
            <Markdown text={r.interpretation} onCite={(n) => showSource(`${r.id}-${n}`)} />
            {r.safety_note && (
              <aside className="aside">
                <div className="aside-title"><ShieldAlert size={16} aria-hidden />Safety and evidence</div>
                <Markdown text={r.safety_note} onCite={(n) => showSource(`${r.id}-${n}`)} />
              </aside>
            )}
            {r.flags.length > 0 && <Banner tone="failed">{r.flags.map((f, i) => <div key={i}>Check: {flagText(f)}</div>)}</Banner>}
            {r.citations.length > 0 && (
              <section className="sources">
                <h3>Sources</h3>
                <ol>{sameSourceOnce(r.citations).map(({ numbers, c, excerpts }) => (
                  <li key={numbers.join("-")} tabIndex={-1} data-cite={numbers.map((n) => `${r.id}-${n}`).join(" ")}>
                    <span className="source-num">{numbers.join(", ")}</span>
                    <span>{c.url ? <a href={c.url} target="_blank" rel="noopener noreferrer">{c.title}</a> : c.title}<CitedPlace page={c.page} section={c.section} title={c.title} /><Passage texts={excerpts} /></span>
                    <EvidenceTag label={c.evidence} />
                  </li>))}
                </ol>
              </section>
            )}
            {r.research_suggestions.length > 0 && (
              <p className="footnote muted">Worth researching: {r.research_suggestions.join(" · ")}. You can prepare these searches from Ask, or in Library under Searches.</p>
            )}
            <div className="turn-actions">
              <button className="btn btn-plain" onClick={() => setCorrecting(true)}><ThumbsDown size={16} aria-hidden /> Something's wrong</button>
            </div>
          </article>
        </section>
      )}
      {correcting && <CorrectSheet topic="lab interpretation" onClose={() => setCorrecting(false)} />}
    </div>
  );
}
