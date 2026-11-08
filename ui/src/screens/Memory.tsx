import { useCallback, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Brain, Plus } from "lucide-react";
import { api, del, message, put, type Correction } from "../api";
import { EmptyState, ErrorText, Field, MenuButton, PageHead, Sheet, StatusLabel, Toast, Working, when } from "../ui/kit";
import { CorrectSheet } from "./Ask";

export function Memory() {
  const queries = useQueryClient();
  const list = useQuery({ queryKey: ["corrections"], queryFn: () => api<Correction[]>("/corrections") });
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<Correction | null>(null);
  const [deleting, setDeleting] = useState<Correction | null>(null);
  const [saved, setSaved] = useState("");
  const [updated, setUpdated] = useState<string | null>(null);
  const clearSaved = useCallback(() => setSaved(""), []);
  const refresh = () => { queries.invalidateQueries({ queryKey: ["corrections"] }); queries.invalidateQueries({ queryKey: ["status"] }); };
  const items = (list.data ?? []).slice().sort((a, b) => b.created_at.localeCompare(a.created_at));

  return (
    <div className="page">
      <PageHead title="Your corrections" back={{ to: "/library", label: "Library" }} sub="What you've taught it. Corrections outrank every other source in answers, protocols and labs."
        actions={<button className="btn btn-filled" onClick={() => setAdding(true)}><Plus size={18} aria-hidden /> Add a correction</button>} />
      <ErrorText error={list.error} />
      {list.isPending ? <Working label="Loading" /> : items.length === 0 ? (
        <EmptyState icon={<Brain size={40} />} title="No corrections yet"
          action={<button className="btn btn-filled" onClick={() => setAdding(true)}>Add a correction</button>}>
          When an answer or protocol gets something wrong, choose Something's wrong, and it's remembered here.
        </EmptyState>
      ) : (
        <div className="card list">
          {items.map((c) => (
            <div key={c.id} className="list-row">
              <span className="row-main">
                <span>{c.correct}</span>
                {c.wrong && <span className="row-sub">Instead of: {c.wrong}</span>}
                <span className="row-sub">{[c.topic && `About ${c.topic}`, c.protocol && "From a protocol you disputed", when(c.created_at)].filter(Boolean).join(" · ")}</span>
                {updated === c.id && <span className="row-sub"><StatusLabel tone="ok">Updated just now</StatusLabel></span>}
              </span>
              <MenuButton label={`Actions for this correction`} quiet items={[
                { label: "Edit…", onSelect: () => setEditing(c) },
                { label: "Forget…", onSelect: () => setDeleting(c), destructive: true },
              ]} />
            </div>
          ))}
        </div>
      )}
      {adding && <CorrectSheet topic="" onClose={() => { setAdding(false); refresh(); }} />}
      {editing && <EditCorrection item={editing} onClose={() => setEditing(null)}
        onSaved={() => { setUpdated(editing.id); setEditing(null); refresh(); setSaved("Saved. The correction is updated."); }} />}
      {saved && <Toast onDone={clearSaved}>{saved}</Toast>}
      {deleting && <ForgetCorrection item={deleting} onClose={() => { setDeleting(null); refresh(); }} />}
    </div>
  );
}

function EditCorrection({ item, onClose, onSaved }: { item: Correction; onClose: () => void; onSaved: () => void }) {
  const [text, setText] = useState(item.correct);
  const [wrong, setWrong] = useState(item.wrong);
  const [error, setError] = useState("");
  const changed = text.trim() !== item.correct || wrong.trim() !== item.wrong;
  const save = async () => {
    try { await put(`/corrections/${item.id}`, { correct: text.trim(), wrong: wrong.trim() }); onSaved(); } catch (e) { setError(message(e)); }
  };
  return (
    <Sheet title="Edit correction" onClose={onClose}
      action={<button className="btn btn-filled btn-small" disabled={!text.trim() || !changed} onClick={save}>Save</button>}>
      <Field label="What's right">
        <textarea className="input" rows={4} value={text} onChange={(e) => setText(e.target.value)} />
      </Field>
      <Field label="What was wrong" hint="Optional. A few words is enough.">
        <textarea className="input" rows={2} value={wrong} onChange={(e) => setWrong(e.target.value)} />
      </Field>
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
      action={<button className="btn btn-destructive-filled btn-small" onClick={forget}>Forget</button>}>
      <p>“{item.correct}”</p>
      <p className="muted">Answers and protocols stop using it. This can't be undone.</p>
      <ErrorText error={error} />
    </Sheet>
  );
}
