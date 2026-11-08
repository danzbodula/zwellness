import { useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { BookOpenText, ChevronRight, Plus, RefreshCw, ThumbsDown } from "lucide-react";
import {
  api, del, message, post, waitForJob, type Job, type Plan, type Proposal, type ProtocolDetail, type ProtocolSummary,
} from "../api";
import { Banner, EmptyState, ErrorText, Field, MenuButton, PageHead, Sheet, StatusLabel, Working, when, type Tone } from "../ui/kit";
import { ProtocolArticle } from "./ProtocolArticle";
import { ProtocolAsk } from "./ProtocolAsk";
import { SearchApproval } from "./Research";
import { CorrectSheet } from "./Ask";

const STATUS: Record<string, [Tone, string]> = {
  draft: ["attention", "Draft, waiting for you"],
  saved: ["ok", "In your library"],
  "needs update": ["attention", "Needs an update"],
};
const protocolStatus = (s: string) => { const [tone, label] = STATUS[s] ?? ["neutral", s]; return <StatusLabel tone={tone}>{label}</StatusLabel>; };

function invalidate(queries: ReturnType<typeof useQueryClient>, name?: string) {
  queries.invalidateQueries({ queryKey: ["protocols"] });
  queries.invalidateQueries({ queryKey: ["status"] });
  queries.invalidateQueries({ queryKey: ["proposals"] });
  if (name) queries.invalidateQueries({ queryKey: ["protocol", name] });
}

export function Protocols() {
  const list = useQuery({ queryKey: ["protocols"], queryFn: () => api<{ saved: ProtocolSummary[]; drafts: ProtocolSummary[] }>("/protocols") });
  const due = useQuery({ queryKey: ["protocols", "due"], queryFn: () => api<ProtocolSummary[]>("/protocols/refresh/due") });
  const [creating, setCreating] = useState(false);
  const drafts = list.data?.drafts ?? [];
  const saved = list.data?.saved ?? [];
  const dueNames = new Set((due.data ?? []).map((p) => p.name));

  const rows = (items: ProtocolSummary[], draft: boolean) => (
    <div className="card list">
      {items.map((p) => (
        <Link key={p.name} to={`/protocols/${p.name}`} className="list-row link-row">
          <span className="row-main"><span className="row-title">{p.title}</span>
            <span className="row-sub">Version {p.version} · researched {when(p.last_researched)}
              {p.flagged_claims > 0 && <span className="text-attention"> · {p.flagged_claims} {p.flagged_claims === 1 ? "claim" : "claims"} to check</span>}</span></span>
          {draft ? protocolStatus("draft") : dueNames.has(p.name) ? <StatusLabel tone="attention">Due for fresh research</StatusLabel> : protocolStatus(p.status)}
          <ChevronRight size={18} className="chev" aria-hidden />
        </Link>
      ))}
    </div>
  );

  return (
    <div className="page">
      <PageHead title="Protocols" sub="Easy-to-read articles from research you approve. Nothing enters your library until you say so."
        actions={<button className="btn btn-filled" onClick={() => setCreating(true)}><Plus size={18} aria-hidden /> New protocol</button>} />
      <ErrorText error={list.error} />
      {list.isPending ? <Working label="Loading protocols" /> : (
        <>
          {drafts.length > 0 && <section className="group"><h2 className="group-title">Drafts waiting for you</h2>{rows(drafts, true)}</section>}
          <section className="group">
            <h2 className="group-title">Your library</h2>
            {saved.length === 0
              ? <div className="card"><EmptyState icon={<BookOpenText size={40} />} title="No protocols yet">Start one with New protocol, for example MCAS or insulin resistance.</EmptyState></div>
              : rows(saved, false)}
          </section>
        </>
      )}
      {creating && <NewProtocol onClose={() => setCreating(false)} />}
    </div>
  );
}

function NewProtocol({ onClose }: { onClose: () => void }) {
  const nav = useNavigate();
  const queries = useQueryClient();
  const [topic, setTopic] = useState("");
  const [focus, setFocus] = useState("");
  const [plan, setPlan] = useState<Plan | null>(null);
  const [writing, setWriting] = useState<number>();
  const [error, setError] = useState("");

  const prepare = async () => {
    setError("");
    try { setPlan(await post<Plan>("/protocols/build", { topic: topic.trim(), focus: focus.trim() })); }
    catch (e) { setError(message(e)); }
  };
  const write = async () => {
    if (!plan) return;
    setWriting(Date.now()); setError("");
    try {
      const draft = await waitForJob<{ name: string }>(await post<Job>(`/protocols/build/${plan.build_id}/write`));
      invalidate(queries);
      nav(`/protocols/${draft.name}`);
    } catch (e) { setError(message(e)); setWriting(undefined); }
  };

  return (
    <Sheet title="New protocol" onClose={onClose} wide
      action={!plan && <button className="btn btn-filled btn-small" disabled={!topic.trim()} onClick={prepare}>Next</button>}>
      {!plan ? (
        <>
          <Field label="Topic" hint="A condition or goal, like MCAS or insulin resistance. No patient details.">
            <input className="input" value={topic} onChange={(e) => setTopic(e.target.value)} />
          </Field>
          <Field label="Focus" hint="Optional, like “for perimenopause” or “gut first”.">
            <input className="input" value={focus} onChange={(e) => setFocus(e.target.value)} />
          </Field>
        </>
      ) : writing !== undefined ? (
        <Working label="Writing the protocol from your sources. This takes a few minutes" since={writing} />
      ) : (
        <>
          <p>These searches gather research for <b>{topic}</b>. Send the ones you want; then the protocol is written here on this computer.</p>
          <SearchApproval proposals={plan.proposals} next={{ label: "Write the protocol", run: write }} />
        </>
      )}
      <ErrorText error={error} />
    </Sheet>
  );
}

export function ProtocolPage() {
  const { name = "" } = useParams();
  const nav = useNavigate();
  const queries = useQueryClient();
  const protocol = useQuery({ queryKey: ["protocol", name], queryFn: () => api<ProtocolDetail>(`/protocols/${name}`) });
  const due = useQuery({ queryKey: ["protocols", "due"], queryFn: () => api<ProtocolSummary[]>("/protocols/refresh/due") });
  const isDue = !!due.data?.some((d) => d.name === name);
  const [sheet, setSheet] = useState<"" | "disagree" | "refresh" | "discard" | "correct" | "keep">("");
  const [busy, setBusy] = useState("");
  const [since, setSince] = useState<number>();
  const [error, setError] = useState("");
  const sections = useMemo(() => (protocol.data?.view.sections ?? []).map((s) => s.heading), [protocol.data?.view]);

  const run = async (label: string, work: () => Promise<unknown>) => {
    setBusy(label); setSince(Date.now()); setError("");
    try { await work(); invalidate(queries, name); } catch (e) { setError(message(e)); }
    setBusy("");
  };

  if (protocol.isPending) return <div className="page"><Working label="Opening the protocol" /></div>;
  if (protocol.isError || !protocol.data) return <div className="page"><ErrorText error={protocol.error} /></div>;
  const p = protocol.data;
  const disputed = !!p.pending_feedback;
  const keep = (acceptFlags: boolean) => run("Saving to your library", () => post(`/protocols/${name}/keep`, { accept_flags: acceptFlags }));

  return (
    <div className="page">
      <PageHead title={p.title} back={{ to: "/protocols", label: "Protocols" }}
        sub={<>{protocolStatus(p.is_draft ? "draft" : p.status)} <span className="muted">· version {p.version} · researched {when(p.last_researched)}</span></>} />

      {p.status === "needs update" && p.update_reason && <Banner tone="attention">You corrected this: {p.update_reason}</Banner>}
      {disputed && (
        <Banner tone="attention" action={<button className="btn btn-tinted btn-small" disabled={!!busy}
          onClick={() => run("Rewriting with the new research", async () => waitForJob(await post<Job>(`/protocols/${name}/revise`)))}>Rewrite it now</button>}>
          You disagreed{p.pending_section ? ` with “${p.pending_section}”` : ""}: {p.pending_feedback}
        </Banner>
      )}
      {isDue && !p.is_draft && (
        <Banner tone="attention" action={<button className="btn btn-tinted btn-small" onClick={() => setSheet("refresh")}><RefreshCw size={16} aria-hidden /> Fresh research</button>}>
          It's been over a month since this was researched. New findings may be out.
        </Banner>
      )}
      {p.flagged_claims > 0 && (
        <Banner tone="attention" action={<button className="btn btn-plain btn-small"
          onClick={() => document.querySelector(".protocol .flagged")?.scrollIntoView({ block: "center" })}>Show the first one</button>}>
          {p.flagged_claims} {p.flagged_claims > 1 ? "points need" : "point needs"} checking: a dose that isn't in its cited source, a point with no source, or a product's brand name. They're marked “Check” below.
        </Banner>
      )}
      {p.is_draft && p.flagged_claims === 0 && (
        <Banner tone="ok">Every point has a source, and every dose matches the source it cites. That's what the checker can confirm: whether a point fits, and whether a source is right for this topic, is yours to judge as you read.</Banner>
      )}
      {p.is_draft && p.changes.length > 0 && (
        <details className="changes"><summary>What changed since the last version ({p.changes.length})</summary>
          <ul>{p.changes.map((c, i) => <li key={i} className={c.startsWith("Removed") ? "removed" : "added"}>{c}</li>)}</ul>
        </details>
      )}

      <div className="row-actions toolbar">
        {p.is_draft && (
          <button className="btn btn-filled" disabled={!!busy || disputed}
            onClick={() => (p.flagged_claims > 0 ? setSheet("keep") : keep(false))}>Keep in library</button>
        )}
        <button className="btn btn-tinted" disabled={!!busy} onClick={() => setSheet("disagree")}><ThumbsDown size={16} aria-hidden /> Disagree</button>
        {p.is_draft && disputed && <span className="footnote muted">Rewrite it first: you disagreed with part of it.</span>}
        <MenuButton label="More actions" items={p.is_draft
          ? [{ label: "Discard draft…", onSelect: () => setSheet("discard"), destructive: true }]
          : [{ label: "Fresh research…", onSelect: () => setSheet("refresh") }, { label: "Teach a correction…", onSelect: () => setSheet("correct") }]} />
      </div>
      {busy && <Working label={busy} since={since} />}
      <ErrorText error={error} />

      <ProtocolArticle view={p.view} />

      <ProtocolAsk name={name} title={p.title} />

      {p.searches.length > 0 && <p className="group-foot">Researched with: {p.searches.map((s) => `“${s}”`).join(", ")}</p>}

      {sheet === "keep" && (
        <Sheet title="Keep with claims to check?" onClose={() => setSheet("")}
          action={<button className="btn btn-filled btn-small" onClick={() => { setSheet(""); keep(true); }}>Keep</button>}>
          <p>{p.flagged_claims} {p.flagged_claims > 1 ? "claims aren't" : "claim isn't"} backed by {p.flagged_claims > 1 ? "their" : "its"} cited source. They stay marked “Check:” in your library, so you'll see them each time you read it.</p>
        </Sheet>
      )}
      {sheet === "disagree" && <Disagree name={name} sections={sections} onClose={() => setSheet("")} />}
      {sheet === "refresh" && <Refresh name={name} onClose={() => setSheet("")} />}
      {sheet === "correct" && <CorrectSheet topic={p.topic} protocol={name} onClose={() => { setSheet(""); invalidate(queries, name); }} />}
      {sheet === "discard" && (
        <Sheet title="Discard this draft?" onClose={() => setSheet("")}
          action={<button className="btn btn-destructive-filled btn-small" onClick={() => run("Discarding", async () => { await del(`/protocols/${name}/draft`); nav("/protocols"); })}>Discard</button>}>
          <p>The draft is deleted. {p.version > 1 ? "The saved version in your library stays as it is." : "Nothing was saved to your library."}</p>
        </Sheet>
      )}
    </div>
  );
}

function Disagree({ name, sections, onClose }: { name: string; sections: string[]; onClose: () => void }) {
  const queries = useQueryClient();
  const [feedback, setFeedback] = useState("");
  const [section, setSection] = useState("");
  const [proposals, setProposals] = useState<Proposal[] | null>(null);
  const [since, setSince] = useState<number>();
  const [error, setError] = useState("");

  const submit = async () => {
    setSince(Date.now()); setError("");
    try {
      const r = await post<{ proposals: Proposal[] }>(`/protocols/${name}/disagree`, { feedback: feedback.trim(), section });
      setProposals(r.proposals);
      invalidate(queries, name);
    } catch (e) { setError(message(e)); }
    setSince(undefined);
  };
  const revise = async () => {
    setSince(Date.now()); setError("");
    try {
      await waitForJob(await post<Job>(`/protocols/${name}/revise`));
      invalidate(queries, name);
      onClose();
    } catch (e) { setError(message(e)); setSince(undefined); }
  };

  return (
    <Sheet title="Disagree" onClose={onClose} wide
      action={proposals === null && <button className="btn btn-filled btn-small" disabled={!feedback.trim() || since !== undefined} onClick={submit}>Next</button>}>
      {proposals === null ? (
        <>
          {sections.length > 0 && (
            <Field label="Which part do you disagree with?">
              <select className="input" value={section} onChange={(e) => setSection(e.target.value)}>
                <option value="">The whole protocol</option>
                {sections.map((s) => <option key={s} value={s}>{s}</option>)}
              </select>
            </Field>
          )}
          <Field label="What's wrong with it" hint="Your objection is also remembered as a correction.">
            <textarea className="input" rows={4} value={feedback} onChange={(e) => setFeedback(e.target.value)} />
          </Field>
          {since !== undefined && <Working label="Thinking of other approaches to look for" since={since} />}
        </>
      ) : since !== undefined ? (
        <Working label="Rewriting with the new research. This takes a few minutes" since={since} />
      ) : (
        <>
          <p>Remembered. These searches look for other approaches. Send the ones you want, and the protocol is rewritten.</p>
          {proposals.length === 0 && <Banner tone="attention">No safe searches came out of that, so it will be rewritten from what's already in your library.</Banner>}
          <SearchApproval proposals={proposals} next={{ label: "Rewrite the protocol", run: revise }} />
        </>
      )}
      <ErrorText error={error} />
    </Sheet>
  );
}

function Refresh({ name, onClose }: { name: string; onClose: () => void }) {
  const queries = useQueryClient();
  const [plan, setPlan] = useState<Plan | null>(null);
  const [result, setResult] = useState<{ new_sources: number; changes: string[]; draft: boolean } | null>(null);
  const [since, setSince] = useState<number>();
  const [error, setError] = useState("");

  const prepare = async () => {
    setError("");
    try { setPlan(await post<Plan>(`/protocols/${name}/refresh`)); } catch (e) { setError(message(e)); }
  };
  const finish = async () => {
    if (!plan) return;
    setSince(Date.now()); setError("");
    try {
      setResult(await waitForJob(await post<Job>(`/protocols/refresh/${plan.build_id}/finish`)));
      invalidate(queries, name);
    } catch (e) { setError(message(e)); }
    setSince(undefined);
  };

  return (
    <Sheet title="Fresh research" onClose={onClose} wide cancelLabel={result ? "Close" : "Cancel"}
      action={!plan && !result && <button className="btn btn-filled btn-small" onClick={prepare}>Next</button>}>
      {result ? (
        result.draft
          ? <Banner tone="ok">Found {result.new_sources} new {result.new_sources === 1 ? "source" : "sources"}. An updated draft is ready with {result.changes.length} {result.changes.length === 1 ? "change" : "changes"}. Read it, then keep it or discard it.</Banner>
          : <Banner tone="ok">Nothing new came back, so the protocol stays as it is. It's marked as researched today.</Banner>
      ) : since !== undefined ? (
        <Working label="Comparing against what's new" since={since} />
      ) : !plan ? (
        <p>This runs the protocol's searches again, each with your OK. If anything new comes back, you get an updated draft to read first. Your saved version doesn't change.</p>
      ) : (
        <SearchApproval proposals={plan.proposals} next={{ label: "Check for changes", run: finish }} />
      )}
      <ErrorText error={error} />
    </Sheet>
  );
}
