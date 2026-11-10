import { Link, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ChevronRight, FlaskConical, NotebookPen, Users } from "lucide-react";
import { api, type ClientDetail, type ClientSummary } from "../api";
import { EmptyState, ErrorText, Group, PageHead, Working, when } from "../ui/kit";

// A client is the name or initials she gives a note or a lab. This page gathers them, and a lab reading for a
// client also reads her reviewed notes for that client, so herbs are checked against the medicines in them.

export const clientPath = (name: string) => `/clients/${encodeURIComponent(name.trim())}`;

/** A client's name as a link to their page, for note and lab headings. */
export function ClientLink({ name }: { name: string }) {
  if (!name.trim()) return null;
  return <Link to={clientPath(name)}>All of {name.trim()}'s notes and labs</Link>;
}

export function Clients() {
  const list = useQuery({ queryKey: ["clients"], queryFn: () => api<ClientSummary[]>("/clients") });
  const clients = list.data ?? [];
  return (
    <div className="page">
      <PageHead title="Clients" back={{ to: "/settings", label: "Settings" }}
        sub="Everyone you've put a name or initials on, in Notes or Labs. Names stay on this computer." />
      <ErrorText error={list.error} />
      {list.isPending ? <Working label="Loading" /> : clients.length === 0 ? (
        <div className="card">
          <EmptyState icon={<Users size={40} />} title="No clients yet">
            When you check a note or add labs, put the client's name or initials on it, and they're gathered here.
          </EmptyState>
        </div>
      ) : (
        <div className="card list">
          {clients.map((c) => (
            <Link key={c.name} to={clientPath(c.name)} className="list-row link-row">
              <span className="row-main">
                <span className="row-title">{c.name}</span>
                <span className="row-sub">
                  {[c.notes && `${c.notes} ${c.notes === 1 ? "note" : "notes"}`, c.labs && `${c.labs} ${c.labs === 1 ? "lab panel" : "lab panels"}`]
                    .filter(Boolean).join(" · ")} · last {when(c.last)}
                </span>
              </span>
              <ChevronRight size={18} className="chev" aria-hidden />
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}

export function ClientPage() {
  const { name = "" } = useParams();
  const client = useQuery({ queryKey: ["client", name], queryFn: () => api<ClientDetail>(`/clients/${encodeURIComponent(name)}`) });
  if (client.isPending) return <div className="page"><Working label="Opening" /></div>;
  if (client.isError || !client.data) return <div className="page"><ErrorText error={client.error} /></div>;
  const c = client.data;
  return (
    <div className="page">
      <PageHead title={c.name} back={{ to: "/clients", label: "Clients" }}
        sub="Their notes and labs together. Reading their labs also reads these notes, so suggestions are checked against the medicines in them." />
      <Group title="Notes">
        {c.notes.length === 0 ? <div className="list-row muted">No notes for {c.name} yet.</div> : c.notes.map((n) => (
          <Link key={n.id} to={`/notes/${n.id}`} className="list-row link-row">
            <span className="row-icon"><NotebookPen size={18} aria-hidden /></span>
            <span className="row-main"><span>{n.category ?? "Handwritten note"}</span><span className="row-sub">Scanned {when(n.created_at)}</span></span>
            <ChevronRight size={18} className="chev" aria-hidden />
          </Link>
        ))}
      </Group>
      <Group title="Labs">
        {c.labs.length === 0 ? <div className="list-row muted">No labs for {c.name} yet.</div> : c.labs.map((l) => (
          <Link key={l.id} to={`/labs/${l.id}`} className="list-row link-row">
            <span className="row-icon"><FlaskConical size={18} aria-hidden /></span>
            <span className="row-main"><span>{l.context ? l.context.split("\n")[0] : "Lab panel"}</span><span className="row-sub">Added {when(l.created_at)}</span></span>
            <ChevronRight size={18} className="chev" aria-hidden />
          </Link>
        ))}
      </Group>
    </div>
  );
}
