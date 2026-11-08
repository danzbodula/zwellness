import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronRight, Inbox, NotebookPen, ZoomIn, ZoomOut } from "lucide-react";
import { api, message, post, put, waitForJob, type Job, type Note, type NoteDetail, type NoteStatus } from "../api";
import { Banner, EmptyState, ErrorText, Group, PageHead, Segmented, StatusLabel, Working, when, type Tone } from "../ui/kit";
import { Markdown } from "../ui/Markdown";

const STATUS: Record<NoteStatus, [Tone, string]> = {
  new: ["progress", "Reading the scan"],
  transcribed: ["attention", "Waiting for your review"],
  reviewed: ["ok", "Reviewed"],
  categorized: ["ok", "Categorized"],
  summarized: ["ok", "Summarized"],
  failed: ["failed", "Couldn't be read"],
};

export function NoteStatusLabel({ status }: { status: NoteStatus }) {
  const [tone, label] = STATUS[status];
  return <StatusLabel tone={tone}>{label}</StatusLabel>;
}

type Filter = "review" | "done" | "all";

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
      setScanResult(found === undefined ? "Checked the scanner folder." : `Checked the scanner folder: ${found} new.`);
      queries.invalidateQueries({ queryKey: ["notes"] });
      queries.invalidateQueries({ queryKey: ["status"] });
    } catch (e) { setError(message(e)); }
    setScanning(false);
  };

  const all = (notes.data ?? []).slice().sort((a, b) => b.created_at.localeCompare(a.created_at));
  const shown = all.filter((n) =>
    filter === "all" ? true : filter === "review" ? ["new", "transcribed", "failed"].includes(n.status) : !["new", "transcribed", "failed"].includes(n.status));

  return (
    <div className="page">
      <PageHead title="Notes" sub="Scanned handwritten notes. Nothing is summarized until you've checked the transcription."
        actions={<button className="btn btn-tinted" onClick={scan} disabled={scanning}><Inbox size={16} /> {scanning ? "Checking…" : "Check the scanner"}</button>} />
      {scanResult && <Banner tone="ok">{scanResult}</Banner>}
      <ErrorText error={error || notes.error} />
      <Segmented label="Show" value={filter} onChange={setFilter}
        options={[{ value: "review", label: "To review" }, { value: "done", label: "Done" }, { value: "all", label: "All" }]} />
      {notes.isPending ? <Working label="Loading notes" /> : shown.length === 0 ? (
        <EmptyState icon={<NotebookPen size={44} />} title={filter === "review" ? "Nothing to review" : "No notes yet"}>
          Scan a note into the scanner folder, then choose Check the scanner.
        </EmptyState>
      ) : (
        <div className="card list">
          {shown.map((n) => (
            <Link key={n.id} to={`/notes/${n.id}`} className="list-row link-row">
              <span className="row-main">
                <span><b>{n.category ? n.category : "Note"}</b> <span className="muted mono small">{n.id.slice(0, 8)}</span></span>
                <span className="row-sub">{when(n.created_at)}{n.flags.length > 0 && ` · ${n.flags.length} words to check`}</span>
              </span>
              <NoteStatusLabel status={n.status} />
              <ChevronRight size={16} className="chev" />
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
  const [zoom, setZoom] = useState(1);
  const [busy, setBusy] = useState("");
  const [since, setSince] = useState<number>();
  const [error, setError] = useState("");

  useEffect(() => { if (note.data) setText(note.data.transcription ?? ""); }, [note.data?.id, note.data?.updated_at]);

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
  const reviewed = !["new", "transcribed", "failed"].includes(n.status);
  const unclear = (text.match(/\[unclear\]/g) ?? []).length;

  return (
    <div className="page page-wide">
      <PageHead title="Review note" sub={<><NoteStatusLabel status={n.status} /> <span className="muted">· scanned {when(n.created_at)}</span></>}
        actions={<Link className="btn btn-plain" to="/notes">All notes</Link>} />
      {n.failure && <Banner tone="failed">{n.failure}</Banner>}
      <div className="review">
        <div className="scan-pane">
          <div className="scan-tools">
            <button className="icon-btn" aria-label="Zoom out" onClick={() => setZoom((z) => Math.max(0.5, z - 0.25))}><ZoomOut size={17} /></button>
            <span className="mono small">{Math.round(zoom * 100)}%</span>
            <button className="icon-btn" aria-label="Zoom in" onClick={() => setZoom((z) => Math.min(3, z + 0.25))}><ZoomIn size={17} /></button>
          </div>
          <div className="scan-well"><img src={`/notes/${n.id}/image`} alt="The scanned note" style={{ width: `${zoom * 100}%` }} /></div>
        </div>
        <div className="text-pane">
          {n.flags.length > 0 && (
            <div className="flags">
              <b>Check these words</b>
              <ul>
                {n.flags.map((f, i) => (
                  <li key={i}><span className="flag-word">{f.word}</span> <span className="muted small">{f.reason}{f.detail && `: ${f.detail}`}</span></li>
                ))}
              </ul>
            </div>
          )}
          {unclear > 0 && <p className="small"><span className="unclear">[unclear]</span> marks {unclear} word{unclear > 1 ? "s" : ""} the reader couldn't make out. Fill them in from the scan, or leave them.</p>}
          <textarea className="input transcription" value={text} onChange={(e) => setText(e.target.value)} readOnly={reviewed}
            aria-label="Transcription" spellCheck={false} />
          {!reviewed ? (
            <div className="row-actions">
              <button className="btn btn-primary" disabled={!!busy || !text.trim()}
                onClick={() => run("Saving", () => put(`/notes/${n.id}/transcription`, { text }))}>This matches the scan</button>
            </div>
          ) : (
            <div className="row-actions">
              <button className="btn btn-tinted" disabled={!!busy}
                onClick={() => run("Sorting the note", async () => waitForJob(await post<Job>(`/notes/${n.id}/categorize`)))}>
                {n.category ? "Re-sort" : "Sort into a category"}</button>
              <button className="btn btn-tinted" disabled={!!busy}
                onClick={() => run("Writing a summary", async () => waitForJob(await post<Job>(`/notes/${n.id}/summarize`)))}>
                {n.summary ? "Summarize again" : "Summarize"}</button>
            </div>
          )}
          {busy && <Working label={busy} since={since} />}
          <ErrorText error={error} />
          {n.category && <p><span className="muted">Category:</span> <b>{n.category}</b></p>}
          {n.summary && <Group title="Summary"><div className="card-pad"><Markdown text={n.summary} /></div></Group>}
        </div>
      </div>
    </div>
  );
}
