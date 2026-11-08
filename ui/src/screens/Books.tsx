import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronRight, Library, Plus } from "lucide-react";
import { api, message, post, readFile, waitForJob, type Book, type Job } from "../api";
import { Banner, EmptyState, ErrorText, Field, PageHead, Sheet, StatusLabel, Working } from "../ui/kit";

const SHELVES = ["Books", "Supplements", "Conditions", "Protocols", "Safety and Interactions", "Labs and Biomarkers"];

export function Books() {
  const books = useQuery({ queryKey: ["books"], queryFn: () => api<Book[]>("/books") });
  const [adding, setAdding] = useState(false);
  const shelves = new Map<string, Book[]>();
  for (const b of books.data ?? []) shelves.set(b.shelf, [...(shelves.get(b.shelf) ?? []), b]);
  const failed = (books.data ?? []).filter((b) => b.status !== "indexed");
  const bookRow = (b: Book) => (
    <div key={`${b.shelf}-${b.file}`} className="list-row">
      <span className="row-main"><span className="row-title">{b.title || b.file}</span>
        <span className="row-sub">{[b.format?.toUpperCase(), b.pages ? `${b.pages} pages` : "", b.evidence.replace(/^Her /, "Your ")].filter(Boolean).join(" · ")}</span></span>
      {b.status !== "indexed" && <StatusLabel tone="failed">{b.error || "Couldn't be read"}</StatusLabel>}
    </div>
  );

  return (
    <div className="page">
      <PageHead title="Books and saved pages" back={{ to: "/library", label: "Library" }} sub="Everything your answers and protocols draw on, shelf by shelf. It all stays on this computer."
        actions={<button className="btn btn-filled" onClick={() => setAdding(true)}><Plus size={18} aria-hidden /> Add a book</button>} />
      <ErrorText error={books.error} />
      {books.isPending ? <Working label="Loading your shelves" /> : shelves.size === 0 ? (
        <EmptyState icon={<Library size={40} />} title="No books yet"
          action={<button className="btn btn-filled" onClick={() => setAdding(true)}>Add a book</button>}>
          Add a book or a saved web page to start a shelf.
        </EmptyState>
      ) : (
        <>
          {failed.length > 0 && (
            <section className="group">
              <h2 className="group-title">Couldn't be read</h2>
              <div className="card list">{failed.map(bookRow)}</div>
            </section>
          )}
          <section className="group">
            <h2 className="group-title">Shelves</h2>
            <div className="card list">
              {[...shelves.entries()].map(([shelf, items]) => (
                <details key={shelf} className="disclosure list-block" open={shelf === "Books"}>
                  <summary className="list-row link-row">
                    <span className="row-main"><span>{shelf}</span><span className="row-sub">{items.length} {items.length === 1 ? "item" : "items"}{shelf === "Books" ? ", your own books" : ", saved by research you approved"}</span></span>
                    <ChevronRight size={18} className="chev" aria-hidden />
                  </summary>
                  <div className="list nested">{items.map(bookRow)}</div>
                </details>
              ))}
            </div>
          </section>
        </>
      )}
      {adding && <AddBook onClose={() => setAdding(false)} />}
    </div>
  );
}

function AddBook({ onClose }: { onClose: () => void }) {
  const queries = useQueryClient();
  const [path, setPath] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [shelf, setShelf] = useState("Books");
  const [since, setSince] = useState<number>();
  const [result, setResult] = useState("");
  const [error, setError] = useState("");
  const add = async () => {
    setSince(Date.now()); setError("");
    try {
      const job = file
        ? await post<Job>("/books/upload", { filename: file.name, data: await readFile(file), shelf })
        : await post<Job>("/books", { path: path.trim(), shelf });
      const r = await waitForJob<{ status: string; chunks: number; error?: string }>(job);
      if (r.status === "failed") setError(r.error ?? "That file couldn't be read.");
      else setResult(r.status === "already indexed" ? "That book is already on your shelves." : "Added. It's ready to answer questions.");
      queries.invalidateQueries({ queryKey: ["books"] });
      queries.invalidateQueries({ queryKey: ["status"] });
    } catch (e) { setError(message(e)); }
    setSince(undefined);
  };
  return (
    <Sheet title="Add a book" onClose={onClose} cancelLabel={result ? "Close" : "Cancel"}
      action={!result && <button className="btn btn-filled btn-small" disabled={(!path.trim() && !file) || since !== undefined} onClick={add}>Add</button>}>
      {result ? <Banner tone="ok">{result}</Banner> : (
        <>
          <Field label="Book or saved page" hint="A PDF or EPUB with selectable text, or a saved web page. Up to 150 MB.">
            <input className="input" type="file" accept=".pdf,.epub,.html,.htm,.txt,.md" aria-label="Choose a book"
              onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
          </Field>
          {!file && (
            <details className="disclosure">
              <summary className="footnote muted">Or a file already on the PC ›</summary>
              <Field label="Location on the PC" hint="Like C:\Users\mom\Books\herbal.pdf">
                <input className="input" value={path} onChange={(e) => setPath(e.target.value)} />
              </Field>
            </details>
          )}
          <Field label="Shelf">
            <select className="input" value={shelf} onChange={(e) => setShelf(e.target.value)}>
              {SHELVES.map((s) => <option key={s}>{s}</option>)}
            </select>
          </Field>
          {since !== undefined && <Working label="Reading the book. Long books take several minutes" since={since} />}
        </>
      )}
      <ErrorText error={error} />
    </Sheet>
  );
}
