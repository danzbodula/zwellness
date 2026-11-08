import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronRight, FlaskConical, Plus, ThumbsDown } from "lucide-react";
import { api, message, post, put, waitForJob, type Job, type LabListItem, type LabRecord, type LabValue } from "../api";
import { Banner, EmptyState, ErrorText, Field, Group, PageHead, Sheet, StatusLabel, Working, when, type Tone } from "../ui/kit";
import { Markdown } from "../ui/Markdown";
import { CorrectSheet } from "./Ask";

const STATUS: Record<string, [Tone, string]> = {
  extracted: ["attention", "Check the values"],
  reviewed: ["ok", "Values checked"],
  interpreted: ["ok", "Interpreted"],
};
const labStatus = (s: string) => { const [tone, label] = STATUS[s] ?? ["neutral", s]; return <StatusLabel tone={tone}>{label}</StatusLabel>; };

export function Labs() {
  const labs = useQuery({ queryKey: ["labs"], queryFn: () => api<LabListItem[]>("/labs") });
  const [adding, setAdding] = useState(false);
  const all = (labs.data ?? []).slice().sort((a, b) => b.created_at.localeCompare(a.created_at));
  return (
    <div className="page">
      <PageHead title="Labs" sub="Paste a lab report. You check every value before anything is interpreted."
        actions={<button className="btn btn-primary" onClick={() => setAdding(true)}><Plus size={16} /> Add labs</button>} />
      <ErrorText error={labs.error} />
      {labs.isPending ? <Working label="Loading labs" /> : all.length === 0 ? (
        <EmptyState icon={<FlaskConical size={44} />} title="No labs yet">Add a lab report to read it holistically.</EmptyState>
      ) : (
        <div className="card list">
          {all.map((l) => (
            <Link key={l.id} to={`/labs/${l.id}`} className="list-row link-row">
              <span className="row-main"><span><b>Lab panel</b> <span className="muted mono small">{l.id.slice(0, 8)}</span></span>
                <span className="row-sub">{when(l.created_at)}</span></span>
              {labStatus(l.status)}
              <ChevronRight size={16} className="chev" />
            </Link>
          ))}
        </div>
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
  const [since, setSince] = useState<number>();
  const [error, setError] = useState("");
  const submit = async () => {
    setSince(Date.now()); setError("");
    try {
      const record = await waitForJob<LabRecord>(await post<Job>("/labs", { text, context }));
      queries.invalidateQueries({ queryKey: ["labs"] });
      queries.invalidateQueries({ queryKey: ["status"] });
      nav(`/labs/${record.id}`);
    } catch (e) { setError(message(e)); setSince(undefined); }
  };
  return (
    <Sheet title="Add labs" onClose={onClose} wide
      footer={<><button className="btn btn-plain" onClick={onClose}>Cancel</button>
        <button className="btn btn-primary" disabled={!text.trim() || since !== undefined} onClick={submit}>Read the values</button></>}>
      <Field label="Lab report" hint="Copy the results from the PDF or portal and paste them here.">
        <textarea className="input" rows={12} value={text} onChange={(e) => setText(e.target.value)} />
      </Field>
      <Field label="What's going on" hint="Optional: symptoms or goals, without names or dates.">
        <textarea className="input" rows={3} value={context} onChange={(e) => setContext(e.target.value)} />
      </Field>
      {since !== undefined && <Working label="Reading the values" since={since} />}
      <ErrorText error={error} />
    </Sheet>
  );
}

const POSITION: Record<string, [Tone, string]> = { "in range": ["ok", "In range"], low: ["failed", "Low"], high: ["failed", "High"] };

/** Where a value sits in its reference range, drawn only when both are plain numbers. */
function RangeBar({ value, range, position }: { value: string; range: string; position: string }) {
  const m = /(-?[\d.]+)\s*[-–]\s*(-?[\d.]+)/.exec(range);
  const v = parseFloat(value);
  if (!m || Number.isNaN(v)) return null;
  const [lo, hi] = [parseFloat(m[1]), parseFloat(m[2])];
  if (!(hi > lo)) return null;
  const span = hi - lo;
  const min = lo - span * 0.5, max = hi + span * 0.5;
  const at = Math.min(100, Math.max(0, ((v - min) / (max - min)) * 100));
  const tone = position === "in range" ? "var(--lab-optimal)" : "var(--lab-outside-range)";
  return (
    <div className="bar" aria-hidden>
      <div className="band" style={{ left: "25%", width: "50%" }} />
      <div className="mark" style={{ left: `calc(${at}% - 2px)`, background: tone }} />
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

  return (
    <div className="page page-wide">
      <PageHead title="Lab panel" sub={<>{labStatus(r.status)} <span className="muted">· added {when(r.created_at)}</span></>}
        actions={<Link className="btn btn-plain" to="/labs">All labs</Link>} />
      {r.context && <p className="muted">{r.context}</p>}
      {missing > 0 && <Banner tone="failed">{missing} value{missing > 1 ? "s weren't" : " wasn't"} found in the report. Check {missing > 1 ? "them" : "it"} against the original.</Banner>}

      <Group title="Values" foot={editable ? "Fix anything that doesn't match the report, then confirm." : undefined}>
        <table className="lab-table">
          <thead><tr><th>Test</th><th>Value</th><th>Unit</th><th>Reference</th><th className="bar-col">Where it sits</th></tr></thead>
          <tbody>
            {values.map((v, i) => {
              const [tone, label] = POSITION[v.position] ?? ["neutral", v.position || "—"];
              return (
                <tr key={i} className={v.in_source ? "" : "row-flagged"}>
                  <td>{editable ? <input className="input input-cell" value={v.name} onChange={(e) => edit(i, "name", e.target.value)} aria-label="Test" /> : v.name}</td>
                  <td className="mono">{editable ? <input className="input input-cell mono" value={v.value} onChange={(e) => edit(i, "value", e.target.value)} aria-label={`${v.name} value`} /> : v.value}</td>
                  <td>{editable ? <input className="input input-cell" value={v.unit} onChange={(e) => edit(i, "unit", e.target.value)} aria-label={`${v.name} unit`} /> : v.unit}</td>
                  <td className="mono">{editable ? <input className="input input-cell mono" value={v.reference_range} onChange={(e) => edit(i, "reference_range", e.target.value)} aria-label={`${v.name} reference range`} /> : v.reference_range}</td>
                  <td className="bar-col"><RangeBar value={v.value} range={v.reference_range} position={v.position} /><StatusLabel tone={tone}>{label}</StatusLabel>
                    {!v.in_source && <span className="status status-failed small"> not in report</span>}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </Group>

      <div className="row-actions">
        {editable && <button className="btn btn-primary" disabled={!!busy} onClick={() => run("Saving", () => put(`/labs/${r.id}/values`, { values }))}>These values are right</button>}
        {!editable && <button className="btn btn-primary" disabled={!!busy}
          onClick={() => run("Interpreting holistically", async () => waitForJob(await post<Job>(`/labs/${r.id}/interpret`)))}>
          {r.interpretation ? "Interpret again" : "Interpret holistically"}</button>}
      </div>
      {busy && <Working label={busy} since={since} />}
      <ErrorText error={error} />

      {r.interpretation && (
        <Group title="Interpretation">
          <div className="card-pad">
            {r.notice && <Banner tone="attention">{r.notice}</Banner>}
            <Markdown text={r.interpretation} />
            {r.safety_note && <div className="safety"><b>Safety and evidence</b><Markdown text={r.safety_note} /></div>}
            {r.flags.length > 0 && <Banner tone="failed">{r.flags.map((f, i) => <div key={i}>{f}</div>)}</Banner>}
            {r.citations.length > 0 && (
              <ol className="citations">{r.citations.map((c, i) => (
                <li key={i}>{c.url ? <a href={c.url} target="_blank" rel="noopener noreferrer">{c.title}</a> : c.title}
                  {c.page && <span className="muted">, p. {c.page}</span>}{c.evidence && <span className="evidence">{c.evidence}</span>}</li>))}
              </ol>
            )}
            {r.research_suggestions.length > 0 && (
              <p className="small muted">Worth researching: {r.research_suggestions.join(" · ")}. Ask for any of these in Research.</p>
            )}
            <button className="btn btn-plain" onClick={() => setCorrecting(true)}><ThumbsDown size={15} /> Something's wrong</button>
          </div>
        </Group>
      )}
      {correcting && <CorrectSheet topic="lab interpretation" onClose={() => setCorrecting(false)} />}
    </div>
  );
}
