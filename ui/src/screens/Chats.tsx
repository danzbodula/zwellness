import { useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { MessageCircle, Plus, Search } from "lucide-react";
import { api, del, message, put, type ChatSummary } from "../api";
import { EmptyState, ErrorText, Field, MenuButton, PageHead, Sheet, Working } from "../ui/kit";

// Her conversations, kept as Claude keeps chats (z-wellness-design §6): the home page opens on a new chat, and the
// past ones are Recents, in the sidebar on a desktop and in a sheet on a phone, each named from its first question.

export const useChats = () => useQuery({
  queryKey: ["chats"], queryFn: () => api<ChatSummary[]>("/chats"),
  refetchInterval: (query) => (query.state.data?.some((c) => c.working) ? 3000 : false),  // a chat finishing elsewhere
});

export function ago(iso: string): string {
  const mins = Math.round((Date.now() - new Date(iso).getTime()) / 60_000);
  if (mins < 1) return "Just now";
  if (mins < 60) return `${mins} ${mins === 1 ? "minute" : "minutes"} ago`;
  const hours = Math.round(mins / 60);
  if (hours < 24) return `${hours} ${hours === 1 ? "hour" : "hours"} ago`;
  const days = Math.round(hours / 24);
  if (days < 7) return `${days} ${days === 1 ? "day" : "days"} ago`;
  return new Date(iso).toLocaleDateString([], { month: "short", day: "numeric" });
}

/** A chat's "…": Rename and Delete, which asks first. */
export function ChatMenu({ chat, onDeleted }: { chat: ChatSummary; onDeleted?: () => void }) {
  const queries = useQueryClient();
  const [renaming, setRenaming] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [name, setName] = useState(chat.title);
  const [error, setError] = useState("");
  const rename = async () => {
    try {
      await put(`/chats/${chat.id}`, { title: name });
      queries.invalidateQueries({ queryKey: ["chats"] });
      queries.invalidateQueries({ queryKey: ["chat", chat.id] });
      setRenaming(false);
    } catch (e) { setError(message(e)); }
  };
  const remove = async () => {
    try {
      await del(`/chats/${chat.id}`);
      queries.invalidateQueries({ queryKey: ["chats"] });
      setDeleting(false);
      onDeleted?.();
    } catch (e) { setError(message(e)); }
  };
  return (
    <>
      <MenuButton label={`Actions for ${chat.title}`} quiet items={[
        { label: "Rename…", onSelect: () => { setName(chat.title); setRenaming(true); } },
        { label: "Delete…", onSelect: () => setDeleting(true), destructive: true },
      ]} />
      {renaming && (
        <Sheet title="Rename chat" onClose={() => setRenaming(false)}
          action={<button className="btn btn-filled btn-small" disabled={!name.trim()} onClick={rename}>Save</button>}>
          <Field label="Chat name"><input className="input" value={name} onChange={(e) => setName(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter" && name.trim()) rename(); }} /></Field>
          <ErrorText error={error} />
        </Sheet>
      )}
      {deleting && (
        <Sheet title="Delete this chat?" onClose={() => setDeleting(false)}
          action={<button className="btn btn-destructive-filled btn-small" onClick={remove}>Delete</button>}>
          <p>“{chat.title}” is removed from Recents. Corrections you taught in it stay in your library.</p>
          <ErrorText error={error} />
        </Sheet>
      )}
    </>
  );
}

/** The desktop sidebar's Recents: titles only, the open chat selected, the last few, then Show all. */
export function SidebarRecents() {
  const { data } = useChats();
  const id = /^\/chat\/([^/]+)/.exec(useLocation().pathname)?.[1];
  const nav = useNavigate();
  const chats = data ?? [];
  if (!chats.length) return null;
  return (
    <div className="recents">
      <div className="sidebar-section">Recents</div>
      {chats.slice(0, 6).map((c) => (
        <div key={c.id} className="side-chat" aria-current={c.id === id ? "page" : undefined}>
          <Link className="side-chat-open" to={`/chat/${c.id}`}>{c.title}</Link>
          {c.working && <span className="side-chat-working" role="img" aria-label="Still thinking" title="Still thinking" />}
          <ChatMenu chat={c} onDeleted={() => { if (c.id === id) nav("/", { state: { fresh: true } }); }} />
        </div>
      ))}
      {chats.length > 6 && <Link to="/chats" className="side-chat-all">Show all</Link>}
    </div>
  );
}

/** Every chat, with a search field: the All chats page and the phone's sheet. */
function ChatList({ onOpened }: { onOpened?: () => void }) {
  const { data, isPending } = useChats();
  const openId = /^\/chat\/([^/]+)/.exec(useLocation().pathname)?.[1];
  const [q, setQ] = useState("");
  const chats = (data ?? []).filter((c) => c.title.toLowerCase().includes(q.trim().toLowerCase()));
  if (isPending) return <Working label="Loading chats" />;
  if (!data?.length) {
    return (
      <EmptyState icon={<MessageCircle size={40} />} title="No chats yet"
        action={<Link className="btn btn-filled" to="/" state={{ fresh: true }} onClick={onOpened}>Ask a question</Link>}>
        Every conversation you have is kept here, on this computer.
      </EmptyState>
    );
  }
  return (
    <>
      <label className="chat-search"><Search size={18} aria-hidden />
        <input type="search" placeholder="Search chats" aria-label="Search chats" value={q} onChange={(e) => setQ(e.target.value)} />
      </label>
      <div className="card list">
        {chats.map((c) => (
          <div key={c.id} className="list-row chat-row" aria-current={c.id === openId ? "page" : undefined}>
            <Link to={`/chat/${c.id}`} className="row-main chat-row-open" onClick={onOpened}>
              <span>{c.title}</span><span className="row-sub">{ago(c.updated_at)}</span>
            </Link>
            <ChatMenu chat={c} />
          </div>
        ))}
        {chats.length === 0 && <div className="list-row muted">No chat matches “{q.trim()}”.</div>}
      </div>
    </>
  );
}

export function ChatsPage() {
  return (
    <div className="page page-narrow">
      <PageHead title="Chats" back={{ to: "/", label: "Ask" }} />
      <ChatList />
    </div>
  );
}

/** The phone's Recents, from the chat's leading button. */
export function RecentsSheet({ onClose }: { onClose: () => void }) {
  const nav = useNavigate();
  return (
    <Sheet title="Chats" onClose={onClose} done="Done"
      lead={<button className="icon-btn" aria-label="New chat" title="New chat" onClick={() => { onClose(); nav("/", { state: { fresh: true } }); }}><Plus size={22} /></button>}>
      <ChatList onOpened={onClose} />
    </Sheet>
  );
}
