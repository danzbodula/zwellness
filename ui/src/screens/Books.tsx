import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Library, Plus } from "lucide-react";
import { api, message, post, waitForJob, type Book, type Job } from "../api";
import { EmptyState, ErrorText, Field, PageHead, Sheet, StatusLabel, Working } from "../ui/kit";

const SHELVES = ["Books", "Supplements", "Conditions", "Protocols", "Safety and Interactions", "Labs and Biomarkers"];

export function Books() {
  const books = useQuery({ queryKey: ["books"], queryFn: () => api<Book[]>("/books") });
  const [adding, setAdding] = useState(false);
  const shelves = new Map<string, Book[]>();
  for (const b of books.data ?? []) shelves.set(b.shelf, [...(shelves.get(b.shelf) ?? []), b]);

  return (
    <div className="page">
      <PageHead title="Books" sub="Everything answers and protocols are drawn from, by shelf. It all stays on this PC."
        actions={<button className="btn btn-primary" onClick={() => setAdding(true)}><Plus size={16} /> Add a book</button>} />
      <ErrorText error={books.error} />
      {books.isPending ? <Working label="Loading shelves" /> : shelves.size === 0 ? (
        <EmptyState icon={<Library size={44} />} title="No books yet">Add a book or saved page to start a shelf.</EmptyState>
      ) : (
        [...shelves.entries()].map(([shelf, items]) => (
          <section key={shelf} className="group">
            <h2 className="group-title">{shelf} <span className="muted">· {items.length}</span></h2>
            <div className="card list">
              {items.map((b) => (
                <div key={`${b.shelf}-${b.file}`} className="list-row">
                  <span className="row-main"><b>{b.title || b.file}</b>
                    <span className="row-sub">{b.format?.toUpperCase()}{b.pages ? ` · ${b.pages} pages` : ""} · {b.chunks} passages{b.evidence ? ` · ${b.evidence}` : ""}</span></span>
                  {b.status === "indexed" ? <StatusLabel tone="ok">Ready</StatusLabel> : <StatusLabel tone="failed">{b.error || "Couldn't be read"}</StatusLabel>}
                </div>
              ))}
            </div>
          </section>
        ))
      )}
      {adding && <AddBook onClose={() => setAdding(false)} />}
    </div>
  );
}

function AddBook({ onClose }: { onClose: () => void }) {
  const queries = useQueryClient();
  const [path, setPath] = useState("");
  const [shelf, setShelf] = useState("Books");
  const [since, setSince] = useState<number>();
  const [result, setResult] = useState("");
  const [error, setError] = useState("");
  const add = async () => {
    setSince(Date.now()); setError("");
    try {
      const r = await waitForJob<{ status: string; chunks: number; error?: string }>(await post<Job>("/books", { path: path.trim(), shelf }));
      if (r.status === "failed") setError(r.error ?? "That file couldn't be read.");
      else setResult(r.status === "already indexed" ? "That book is already on your shelves." : `Added: ${r.chunks} passages ready to search.`);
      queries.invalidateQueries({ queryKey: ["books"] });
      queries.invalidateQueries({ queryKey: ["status"] });
    } catch (e) { setError(message(e)); }
    setSince(undefined);
  };
  return (
    <Sheet title="Add a book" onClose={onClose}
      footer={result ? <button className="btn btn-primary" onClick={onClose}>Done</button>
        : <><button className="btn btn-plain" onClick={onClose}>Cancel</button>
          <button className="btn btn-primary" disabled={!path.trim() || since !== undefined} onClick={add}>Add</button></>}>
      {result ? <p>{result}</p> : (
        <>
          <Field label="File on the PC" hint="The full path of a PDF, EPUB or saved web page on the PC, like C:\Users\mom\Books\herbal.pdf">
            <input className="input mono" value={path} onChange={(e) => setPath(e.target.value)} />
          </Field>
          <Field label="Shelf">
            <select className="input" value={shelf} onChange={(e) => setShelf(e.target.value)}>
              {SHELVES.map((s) => <option key={s}>{s}</option>)}
            </select>
          </Field>
          {since !== undefined && <Working label="Reading the book. Long books take several minutes." since={since} />}
        </>
      )}
      <ErrorText error={error} />
    </Sheet>
  );
}
