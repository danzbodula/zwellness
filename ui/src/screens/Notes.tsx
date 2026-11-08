import { useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronRight, Inbox, NotebookPen, ZoomIn, ZoomOut } from "lucide-react";
import { api, message, post, put, waitForJob, type Job, type Note, type NoteDetail, type NoteStatus } from "../api";
import { Banner, EmptyState, ErrorText, Field, PageHead, Segmented, StatusLabel, Working, when, type Tone } from "../ui/kit";
import { Markdown } from "../ui/Markdown";
import { ClientLink } from "./Clients";

const STATUS: Record<NoteStatus, [Tone, string]> = {
  new: ["progress", "Reading the scan"],
  transcribed: ["attention", "Check against the scan"],
  reviewed: ["ok", "Checked"],
  categorized: ["ok", "Sorted"],
  summarized: ["ok", "Summarized"],
  failed: ["failed", "Couldn't be read"],
};

export function NoteStatusLabel({ status }: { status: NoteStatus }) {
  const [tone, label] = STATUS[status];
  return <StatusLabel tone={tone}>{label}</StatusLabel>;
}

type Filter = "review" | "done";
const TO_REVIEW = ["new", "transcribed", "failed"];

export function Notes() {
  const queries = useQueryClient();
  const [filter, setFilter] = useState<Filter>("review");
  const notes = useQuery({ queryKey: ["notes"], queryFn: () => api<Note[]>("/notes"), refetchInterval: 10_000 });
  const [scanning, setScanning] = useState(false);
  const [scanResult, setScanResult] = useState("");
  const [error, setError] = useState("");

  const scan = async () => {
    setScanning(true); setError(""); setScanResult("");
    try {
      const result = await post<Record<string, unknown>>("/notes/scan");
      const found = Object.values(result).find((v) => typeof v === "number") as number | undefined;
      setScanResult(found ? `Found ${found} new ${found === 1 ? "scan" : "scans"}. ${found === 1 ? "It's" : "They're"} being read now.` : "No new scans in the scanner folder.");
      queries.invalidateQueries({ queryKey: ["notes"] });
      queries.invalidateQueries({ queryKey: ["status"] });
    } catch (e) { setError(message(e)); }
    setScanning(false);
  };

  const all = (notes.data ?? []).slice().sort((a, b) => b.created_at.localeCompare(a.created_at));
  const shown = all.filter((n) => (filter === "review") === TO_REVIEW.includes(n.status));

  return (
    <div className="page">
      <PageHead title="Notes" sub="Your scanned handwritten notes. Nothing is summarized until you've checked the words against the scan."
        actions={all.length > 0 && <button className="btn btn-tinted" onClick={scan} disabled={scanning}><Inbox size={18} aria-hidden /> {scanning ? "Checking…" : "Check the scanner"}</button>} />
      {scanResult && <Banner tone="ok">{scanResult}</Banner>}
      <ErrorText error={error || notes.error} />
      <Segmented label="Show" value={filter} onChange={setFilter}
        options={[{ value: "review", label: "To check" }, { value: "done", label: "Done" }]} />
      {notes.isPending ? <Working label="Loading notes" /> : shown.length === 0 ? (
        <EmptyState icon={<NotebookPen size={40} />} title={filter === "review" ? "Nothing to check" : "No finished notes yet"}
          action={filter === "review" && all.length === 0 ? <button className="btn btn-filled" onClick={scan} disabled={scanning}>{scanning ? "Checking…" : "Check the scanner"}</button> : undefined}>
          Scan a note with the scanner, then check the scanner here.
        </EmptyState>
      ) : (
        <div className="card list">
          {shown.map((n) => (
            <Link key={n.id} to={`/notes/${n.id}`} className="list-row link-row">
              <span className="row-main">
                <span className="row-title">{[n.client, n.category ?? "Handwritten note"].filter(Boolean).join(" · ")}</span>
                <span className="row-sub">Scanned {when(n.created_at)}{TO_REVIEW.includes(n.status) && n.flags.length > 0 && ` · ${n.flags.length} ${n.flags.length === 1 ? "word" : "words"} to check`}</span>
              </span>
              <NoteStatusLabel status={n.status} />
              <ChevronRight size={18} className="chev" aria-hidden />
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}

export function NoteReview() {
  const { id = "" } = useParams();
  const queries = useQueryClient();
  const note = useQuery({ queryKey: ["note", id], queryFn: () => api<NoteDetail>(`/notes/${id}`) });
  const [text, setText] = useState("");
  const [client, setClient] = useState("");
  const [zoom, setZoom] = useState(1);
  const [busy, setBusy] = useState("");
  const [since, setSince] = useState<number>();
  const [error, setError] = useState("");
  const box = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    if (note.data) { setText(note.data.transcription ?? ""); setClient(note.data.client ?? ""); }
  }, [note.data?.id, note.data?.updated_at]);

  /** Selects the next place a word appears in the text, so she can fix it from the scan. */
  const show = (word: string) => {
    const el = box.current;
    if (!el) return;
    const from = el.selectionEnd ?? 0;
    const at = text.indexOf(word, from) >= 0 ? text.indexOf(word, from) : text.indexOf(word);
    if (at < 0) return;
    el.focus();
    el.setSelectionRange(at, at + word.length);
  };

  const refresh = () => {
    queries.invalidateQueries({ queryKey: ["note", id] });
    queries.invalidateQueries({ queryKey: ["notes"] });
    queries.invalidateQueries({ queryKey: ["status"] });
  };
  const run = async (label: string, work: () => Promise<unknown>) => {
    setBusy(label); setSince(Date.now()); setError("");
    try { await work(); refresh(); } catch (e) { setError(message(e)); }
    setBusy("");
  };

  if (note.isPending) return <div className="page"><Working label="Opening the note" /></div>;
  if (note.isError || !note.data) return <div className="page"><ErrorText error={note.error} /></div>;
  const n = note.data;
  const reviewed = !TO_REVIEW.includes(n.status);
  const unclear = (text.match(/\[unclear\]/g) ?? []).length;

  return (
    <div className="page page-wide">
      <PageHead title={[n.client, n.category ?? (reviewed ? "Handwritten note" : "Check this note")].filter(Boolean).join(" · ")} back={{ to: "/notes", label: "Notes" }}
        sub={<><NoteStatusLabel status={n.status} /> <span className="muted">· scanned {when(n.created_at)}</span>{n.client && <> · <ClientLink name={n.client} /></>}</>} />
      {n.failure && <Banner tone="failed">{n.failure}</Banner>}
      <div className="review">
        <div className="scan-pane">
          <div className="scan-tools">
            <span>The scan</span>
            <span>
              <button className="icon-btn" aria-label="Zoom out" onClick={() => setZoom((z) => Math.max(0.5, z - 0.25))}><ZoomOut size={18} /></button>
              <span className="mono">{Math.round(zoom * 100)}%</span>
              <button className="icon-btn" aria-label="Zoom in" onClick={() => setZoom((z) => Math.min(3, z + 0.25))}><ZoomIn size={18} /></button>
            </span>
          </div>
          <div className="scan-well"><img src={`/notes/${n.id}/image`} alt="The scanned note" style={{ width: `${zoom * 100}%` }} /></div>
        </div>
        <div className="text-pane">
          {!reviewed && (
            <p className="muted">Read the words against the scan and fix anything that's wrong. Nothing is changed for you.</p>
          )}
          {n.flags.length > 0 && !reviewed && (
            <div className="flags">
              <b>Check these words</b>
              <ul>
                {n.flags.map((f, i) => (
                  <li key={i}><button className="link-button flag-word" onClick={() => show(f.word)} title="Show it in the text">{f.word}</button> <span className="muted footnote">{f.reason}{f.detail && `: ${f.detail}`}</span></li>
                ))}
              </ul>
            </div>
          )}
          {unclear > 0 && !reviewed && (
            <div className="flags">
              <p><span className="unclear">[unclear]</span> marks {unclear} {unclear > 1 ? "words" : "word"} the reader couldn't make out. Type what the scan says in {unclear > 1 ? "their place" : "its place"}, or leave {unclear > 1 ? "them" : "it"} marked.</p>
              <button className="btn btn-tinted btn-small" onClick={() => show("[unclear]")}>Show the next one</button>
            </div>
          )}
          {!reviewed && (
            <Field label="Client" hint="A name or initials, so you can find this note later. It stays on this computer.">
              <input className="input" value={client} onChange={(e) => setClient(e.target.value)} placeholder="For example, J.T." />
            </Field>
          )}
          <div className="scan-tools"><span>What the note says</span></div>
          <textarea ref={box} className="input transcription" value={text} onChange={(e) => setText(e.target.value)} readOnly={reviewed}
            aria-label="What the note says" spellCheck={false} />
          {!reviewed ? (
            <div className="row-actions">
              <button className="btn btn-filled" disabled={!!busy || !text.trim()}
                onClick={() => run("Saving", () => put(`/notes/${n.id}/transcription`, { text, client }))}>Save: it matches the scan</button>
              <span className="footnote muted">Your changes are saved with it. Then it can be summarized.</span>
            </div>
          ) : (
            <div className="row-actions">
              <button className="btn btn-filled" disabled={!!busy}
                onClick={() => run("Writing a summary", async () => waitForJob(await post<Job>(`/notes/${n.id}/summarize`)))}>
                {n.summary ? "Summarize again" : "Summarize"}</button>
              <button className="btn btn-tinted" disabled={!!busy}
                onClick={() => run("Sorting the note", async () => waitForJob(await post<Job>(`/notes/${n.id}/categorize`)))}>
                {n.category ? "Sort again" : "Sort into a category"}</button>
            </div>
          )}
          {busy && <Working label={busy} since={since} />}
          <ErrorText error={error} />
          {n.summary && (
            <section className="group">
              <h2 className="group-title">Summary</h2>
              <div className="card card-pad"><Markdown text={n.summary} /></div>
            </section>
          )}
        </div>
      </div>
    </div>
  );
}
