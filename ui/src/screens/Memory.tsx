import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Brain, Plus } from "lucide-react";
import { api, del, message, put, type Correction } from "../api";
import { EmptyState, ErrorText, PageHead, Sheet, Working, when } from "../ui/kit";
import { CorrectSheet } from "./Ask";

export function Memory() {
  const queries = useQueryClient();
  const list = useQuery({ queryKey: ["corrections"], queryFn: () => api<Correction[]>("/corrections") });
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<Correction | null>(null);
  const [deleting, setDeleting] = useState<Correction | null>(null);
  const refresh = () => { queries.invalidateQueries({ queryKey: ["corrections"] }); queries.invalidateQueries({ queryKey: ["status"] }); };
  const items = (list.data ?? []).slice().sort((a, b) => b.created_at.localeCompare(a.created_at));

  return (
    <div className="page">
      <PageHead title="Memory" sub="Your corrections. They outrank every other source, in answers, protocols and labs."
        actions={<button className="btn btn-primary" onClick={() => setAdding(true)}><Plus size={16} /> Add a correction</button>} />
      <ErrorText error={list.error} />
      {list.isPending ? <Working label="Loading" /> : items.length === 0 ? (
        <EmptyState icon={<Brain size={44} />} title="No corrections yet">
          When something's wrong in an answer or protocol, choose Something's wrong. It's remembered here.
        </EmptyState>
      ) : (
        <div className="card list">
          {items.map((c) => (
            <div key={c.id} className="list-row correction">
              <span className="row-main">
                <span>{c.correct}</span>
                {c.wrong && <span className="row-sub">Instead of: <s>{c.wrong}</s></span>}
                <span className="row-sub">{c.topic && `${c.topic} · `}{c.protocol && `protocol ${c.protocol} · `}{when(c.created_at)}</span>
              </span>
              <span className="row-buttons">
                <button className="btn btn-plain" onClick={() => setEditing(c)}>Edit</button>
                <button className="btn btn-plain btn-danger" onClick={() => setDeleting(c)}>Forget</button>
              </span>
            </div>
          ))}
        </div>
      )}
      {adding && <CorrectSheet topic="" onClose={() => { setAdding(false); refresh(); }} />}
      {editing && <EditCorrection item={editing} onClose={() => { setEditing(null); refresh(); }} />}
      {deleting && <ForgetCorrection item={deleting} onClose={() => { setDeleting(null); refresh(); }} />}
    </div>
  );
}

function EditCorrection({ item, onClose }: { item: Correction; onClose: () => void }) {
  const [text, setText] = useState(item.correct);
  const [error, setError] = useState("");
  const save = async () => {
    try { await put(`/corrections/${item.id}`, { correct: text.trim() }); onClose(); } catch (e) { setError(message(e)); }
  };
  return (
    <Sheet title="Edit correction" onClose={onClose}
      footer={<><button className="btn btn-plain" onClick={onClose}>Cancel</button><button className="btn btn-primary" disabled={!text.trim()} onClick={save}>Save</button></>}>
      <textarea className="input" rows={4} value={text} onChange={(e) => setText(e.target.value)} aria-label="Correction" />
      <ErrorText error={error} />
    </Sheet>
  );
}

function ForgetCorrection({ item, onClose }: { item: Correction; onClose: () => void }) {
  const [error, setError] = useState("");
  const forget = async () => {
    try { await del(`/corrections/${item.id}`); onClose(); } catch (e) { setError(message(e)); }
  };
  return (
    <Sheet title="Forget this correction?" onClose={onClose}
      footer={<><button className="btn btn-plain" onClick={onClose}>Cancel</button><button className="btn btn-destructive" onClick={forget}>Forget it</button></>}>
      <p>“{item.correct}”</p>
      <p className="muted">Answers and protocols stop using it. This can't be undone.</p>
      <ErrorText error={error} />
    </Sheet>
  );
}
