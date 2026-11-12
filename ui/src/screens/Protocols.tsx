import { useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { BookOpenText, ChevronRight, Plus, ThumbsDown } from "lucide-react";
import { api, del, message, post, waitForJob, type Job, type ProtocolDetail, type ProtocolSummary } from "../api";
import { Banner, EmptyState, ErrorText, Field, MenuButton, PageHead, Sheet, StatusLabel, Working, when, type Tone } from "../ui/kit";
import { ProtocolArticle } from "./ProtocolArticle";
import { ProtocolAsk } from "./ProtocolAsk";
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
  if (name) queries.invalidateQueries({ queryKey: ["protocol", name] });
}

export function Protocols() {
  const list = useQuery({ queryKey: ["protocols"], queryFn: () => api<{ saved: ProtocolSummary[]; drafts: ProtocolSummary[] }>("/protocols") });
  const [creating, setCreating] = useState(false);
  const drafts = list.data?.drafts ?? [];
  const saved = list.data?.saved ?? [];

  const rows = (items: ProtocolSummary[], draft: boolean) => (
    <div className="card list">
      {items.map((p) => (
        <Link key={p.name} to={`/protocols/${p.name}`} className="list-row link-row">
          <span className="row-main"><span className="row-title">{p.title}</span>
            <span className="row-sub">Version {p.version} · written {when(p.last_researched)}
              {p.flagged_claims > 0 && <span className="text-attention"> · {p.flagged_claims} {p.flagged_claims === 1 ? "claim" : "claims"} to check</span>}</span></span>
          {protocolStatus(draft ? "draft" : p.status)}
          <ChevronRight size={18} className="chev" aria-hidden />
        </Link>
      ))}
    </div>
  );

  return (
    <div className="page">
      <PageHead title="Protocols" sub="Easy-to-read articles written from your library. Nothing enters it until you say so."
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
  const [writing, setWriting] = useState<number>();
  const [error, setError] = useState("");

  const write = async () => {
    setWriting(Date.now()); setError("");
    try {
      const draft = await waitForJob<{ name: string }>(await post<Job>("/protocols/build", { topic: topic.trim(), focus: focus.trim() }));
      invalidate(queries);
      nav(`/protocols/${draft.name}`);
    } catch (e) { setError(message(e)); setWriting(undefined); }
  };

  return (
    <Sheet title="New protocol" onClose={onClose} wide
      action={writing === undefined && <button className="btn btn-filled btn-small" disabled={!topic.trim()} onClick={write}>Write it</button>}>
      {writing === undefined ? (
        <>
          <Field label="Topic" hint="A condition or goal, like MCAS or insulin resistance. No patient details.">
            <input className="input" value={topic} onChange={(e) => setTopic(e.target.value)} />
          </Field>
          <Field label="Focus" hint="Optional, like “for perimenopause” or “gut first”.">
            <input className="input" value={focus} onChange={(e) => setFocus(e.target.value)} />
          </Field>
          <p className="footnote muted">It's written on this computer from your books, saved pages and the site articles. Nothing is searched. To add to what it can draw on, ask with Search turned on and save the pages you want.</p>
        </>
      ) : (
        <Working label="Writing the protocol from your library. This takes a few minutes" since={writing} />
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
  const [sheet, setSheet] = useState<"" | "disagree" | "discard" | "correct" | "keep">("");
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
        sub={<>{protocolStatus(p.is_draft ? "draft" : p.status)} <span className="muted">· version {p.version} · written {when(p.last_researched)}</span></>} />

      {p.status === "needs update" && p.update_reason && <Banner tone="attention">You corrected this: {p.update_reason}</Banner>}
      {disputed && (
        <Banner tone="attention" action={<button className="btn btn-tinted btn-small" disabled={!!busy}
          onClick={() => run("Rewriting from your library", async () => waitForJob(await post<Job>(`/protocols/${name}/revise`)))}>Rewrite it now</button>}>
          You disagreed{p.pending_section ? ` with “${p.pending_section}”` : ""}: {p.pending_feedback}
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
          : [{ label: "Teach a correction…", onSelect: () => setSheet("correct") }]} />
      </div>
      {busy && <Working label={busy} since={since} />}
      <ErrorText error={error} />

      <ProtocolArticle view={p.view} />

      <ProtocolAsk name={name} title={p.title} />

      {sheet === "keep" && (
        <Sheet title="Keep with claims to check?" onClose={() => setSheet("")}
          action={<button className="btn btn-filled btn-small" onClick={() => { setSheet(""); keep(true); }}>Keep</button>}>
          <p>{p.flagged_claims} {p.flagged_claims > 1 ? "claims aren't" : "claim isn't"} backed by {p.flagged_claims > 1 ? "their" : "its"} cited source. They stay marked “Check:” in your library, so you'll see them each time you read it.</p>
        </Sheet>
      )}
      {sheet === "disagree" && <Disagree name={name} sections={sections} onClose={() => setSheet("")} />}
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
  const [since, setSince] = useState<number>();
  const [error, setError] = useState("");

  // Her objection is remembered first, so it holds even if the rewrite fails; the page then offers "Rewrite it now".
  const submit = async () => {
    setSince(Date.now()); setError("");
    try {
      await post(`/protocols/${name}/disagree`, { feedback: feedback.trim(), section });
      invalidate(queries, name);
      await waitForJob(await post<Job>(`/protocols/${name}/revise`));
      invalidate(queries, name);
      onClose();
    } catch (e) { setError(message(e)); setSince(undefined); }
  };

  return (
    <Sheet title="Disagree" onClose={onClose} wide
      action={since === undefined && <button className="btn btn-filled btn-small" disabled={!feedback.trim()} onClick={submit}>Rewrite it</button>}>
      {since === undefined ? (
        <>
          {sections.length > 0 && (
            <Field label="Which part do you disagree with?">
              <select className="input" value={section} onChange={(e) => setSection(e.target.value)}>
                <option value="">The whole protocol</option>
                {sections.map((s) => <option key={s} value={s}>{s}</option>)}
              </select>
            </Field>
          )}
          <Field label="What's wrong with it" hint="Your objection is remembered as a correction, and that part is rewritten from your library. Nothing is searched.">
            <textarea className="input" rows={4} value={feedback} onChange={(e) => setFeedback(e.target.value)} />
          </Field>
        </>
      ) : (
        <Working label="Remembered. Rewriting from your library. This takes a few minutes" since={since} />
      )}
      <ErrorText error={error} />
    </Sheet>
  );
}
