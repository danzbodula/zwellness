import { useQuery } from "@tanstack/react-query";
import { Search } from "lucide-react";
import { api } from "../api";
import { EmptyState, ErrorText, PageHead, Working, when } from "../ui/kit";

/** One line of the outbound log: what left this PC, and when. Never what came back. */
type Sent = { at: string; via: string; query?: string; url?: string; provider?: string };

/** The outbound log: every search and page address that left this computer, newest first. Nothing is sent from
 * here. Search runs only from a chat with Search turned on, or when she saves a page. */
export function Research() {
  const sent = useQuery({ queryKey: ["sent"], queryFn: () => api<Sent[]>("/research/sent") });
  const entries = sent.data ?? [];

  return (
    <div className="page">
      <PageHead title="Sent searches" back={{ to: "/library", label: "Library" }}
        sub="The exact words and page addresses that left this computer. Search runs only when you turn it on for a question, or save a page." />
      <ErrorText error={sent.error} />
      <section className="group">
        {sent.isPending ? <Working label="Loading" />
          : entries.length === 0 ? (
            <div className="card"><EmptyState icon={<Search size={40} />} title="Nothing sent yet">When you ask with Search turned on, each search it sends is listed here.</EmptyState></div>
          ) : (
            <div className="card list">
              {entries.map((e, i) => (
                <div key={`${e.at}-${i}`} className="list-row">
                  <span className="row-main"><span className="query">{e.query ? `“${e.query}”` : e.url}</span>
                    <span className="row-sub">{e.query ? "Searched" : "Page read"} {when(e.at)}{e.provider ? ` · ${e.provider}` : ""}</span></span>
                </div>
              ))}
            </div>
          )}
      </section>
    </div>
  );
}
