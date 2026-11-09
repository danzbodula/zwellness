import { Link } from "react-router-dom";
import { Brain, ChevronRight, ClipboardCheck, Globe, Leaf, Library as LibraryIcon, Search, Settings as SettingsIcon, Users, type LucideIcon, Pill } from "lucide-react";
import type { Status } from "../api";
import { Banner, PageHead } from "../ui/kit";

/** The pages that live inside Library, so the sidebar can mark Library while she's in one of them. */
export const LIBRARY_PATHS = ["/research", "/web", "/reviews", "/sources", "/memory", "/books", "/clients", "/doses"];

function Row({ to, icon: Icon, label, sub, value, attention, className = "" }: {
  to: string; icon: LucideIcon; label: string; sub?: string; value?: string | number; attention?: boolean; className?: string;
}) {
  return (
    <Link to={to} className={`list-row link-row ${className}`}>
      <span className="row-icon"><Icon size={18} aria-hidden /></span>
      <span className="row-main"><span>{label}</span>{sub && <span className="row-sub">{sub}</span>}</span>
      {value !== undefined && (attention ? <span className="nav-count">{value}</span> : <span className="row-value">{value}</span>)}
      <ChevronRight size={18} className="chev" aria-hidden />
    </Link>
  );
}

export function Library({ status }: { status: Status }) {
  const waiting = status.searches_waiting;
  return (
    <div className="page">
      <PageHead title="Library" sub="What your answers and protocols draw on, and the research you've approved." />
      {status.site_index.due && !status.site_index.downloading && (
        <Banner tone="attention" action={<Link className="btn btn-tinted btn-small" to="/sources">Update them</Link>}>
          The holistic site articles haven't been updated in over a month.
        </Banner>
      )}
      <div className="card list with-icons">
        <Row to="/research" icon={Search} label="Searches"
          sub={waiting ? `${waiting} waiting for your OK` : "The words that have left this computer, and any waiting for your OK"}
          value={waiting || undefined} attention={!!waiting} />
        <Row to="/doses" icon={Pill} label="Dose lookup" sub="Type an herb, get its usual dose and cautions" />
        <Row to="/web" icon={Globe} label="Web research" sub="Save an article from a link, or ask the web a question" />
        <Row to="/books" icon={LibraryIcon} label="Books and saved pages" value={status.sources.indexed} />
        <Row to="/sources" icon={Leaf} label="Where research comes from" sub={`Holistic lean ${status.holistic_lean} of 10 · ${status.site_index.articles.toLocaleString()} site articles`} />
        <Row to="/clients" icon={Users} label="Clients" sub="Each client's notes and labs together" />
        <Row to="/reviews" icon={ClipboardCheck} label="Review answers" sub="Z Wellness beside Claude, for you to mark Good or Bad" />
        <Row to="/memory" icon={Brain} label="Your corrections" value={status.corrections} />
        <Row to="/settings" icon={SettingsIcon} label="Settings" className="phone-only" />
      </div>
    </div>
  );
}
