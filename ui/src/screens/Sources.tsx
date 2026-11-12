import { useCallback, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronRight, Download } from "lucide-react";
import { api, message, post, put, type Crawl, type SiteRow, type Sources as SourcesData } from "../api";
import { CategoryTag, ErrorText, Group, PageHead, StatusLabel, Toast, Toggle, Working, when } from "../ui/kit";

export function Sources() {
  const queries = useQueryClient();
  const sources = useQuery({ queryKey: ["sources"], queryFn: () => api<SourcesData>("/sources") });
  const crawl = useQuery({
    queryKey: ["crawl"], queryFn: () => api<Crawl>("/sites/crawl"),
    refetchInterval: (q) => (q.state.data?.running ? 3000 : false),
  });
  const [error, setError] = useState("");
  const [saved, setSaved] = useState("");
  const clearSaved = useCallback(() => setSaved(""), []);

  const change = async (body: Record<string, unknown>, what: string) => {
    setError("");
    try {
      queries.setQueryData(["sources"], await put<SourcesData>("/sources", body));
      queries.invalidateQueries({ queryKey: ["status"] });
      setSaved(what);
    } catch (e) { setError(message(e)); }
  };
  const label = (name: string) => (sources.data?.sites ?? []).find((r) => r.name === name)?.label ?? name;
  const startCrawl = async () => {
    setError("");
    try { queries.setQueryData(["crawl"], await post<Crawl>("/sites/crawl", {})); } catch (e) { setError(message(e)); }
  };

  if (sources.isPending) return <div className="page"><Working label="Loading your sources" /></div>;
  if (sources.isError || !sources.data) return <div className="page"><ErrorText error={sources.error} /></div>;
  const { prefs } = sources.data;
  const c = crawl.data;

  const row = (r: SiteRow) => {
    const always = prefs.allowed.includes(r.name);
    return (
      <div key={r.name} className="list-row">
        <span className="row-main"><span className="row-title">{r.label}</span><span className="row-sub">{r.name}</span></span>
        <CategoryTag category={r.category} />
        {always ? <StatusLabel tone="ok">Always used</StatusLabel>
          : r.used ? <StatusLabel tone="ok">Used</StatusLabel>
          : <StatusLabel tone="neutral">Blocked</StatusLabel>}
        {!r.used
          ? <button className="btn btn-plain" onClick={() => change({ allow: r.name }, `Saved. ${label(r.name)} is used.`)}>Allow</button>
          : <button className="btn btn-plain" onClick={() => change({ block: r.name }, `Saved. ${label(r.name)} is blocked and never used.`)}>Block</button>}
      </div>
    );
  };

  const sitesByCategory = (["holistic", "research", "contested", "conventional", "mixed"] as const)
    .map((cat) => [cat, sources.data.sites.filter((s) => s.category === cat)] as const)
    .filter(([, list]) => list.length > 0);
  const blocked = sources.data.sites.filter((r) => prefs.blocked.includes(r.name));
  const siteTitle: Record<string, string> = {
    holistic: "Holistic sites", research: "Research sites", contested: "Contested sites", conventional: "Conventional sites", mixed: "Mixed sites",
  };

  return (
    <div className="page">
      <PageHead title="Sites" back={{ to: "/library", label: "Library" }} sub="Your own books and saved pages always come first. Every site here is used unless you block it." />
      <ErrorText error={error} />
      {saved && <Toast onDone={clearSaved}>{saved}</Toast>}

      <Group title="Sites the directory doesn't know">
        <div className="list-row">
          <span className="row-main">Use unlisted sites<span className="row-sub">On, Search also reads sites the directory doesn't list, after the listed ones, marked Unrated website. Off keeps Search to listed sites.</span></span>
          <Toggle label="Use unlisted sites" checked={prefs.unknown_sites} onChange={(on) => change({ unknown_sites: on }, on ? "Saved. Unlisted sites are used." : "Saved. Only listed sites are used.")} />
        </div>
      </Group>

      <section className="group">
        <h2 className="group-title">Holistic site articles on this computer</h2>
        <div className="card card-pad">
          {c && <p><span className="num row-title">{c.index.pages.toLocaleString()}</span> articles · last updated {when(c.index.last_crawl)}</p>}
          {c?.running ? (
            <>
              <Working label={`Downloading: ${c.saved.toLocaleString()} new so far`} />
              <ul className="crawl-sites">
                {Object.entries(c.sites).map(([site, s]) => <li key={site}>{site}: {s.status}, {s.saved} new</li>)}
              </ul>
            </>
          ) : (
            <div><button className="btn btn-tinted" onClick={startCrawl}><Download size={18} aria-hidden /> Update the articles</button></div>
          )}
        </div>
        <p className="group-foot">Downloads articles from the holistic sites so they can be searched here without sending anything. No search words go out, and each site's rules for automated visitors are followed.</p>
      </section>

      {blocked.length > 0 && <Group title="Blocked: never used">{blocked.map(row)}</Group>}

      <section className="group">
        <h2 className="group-title">Every site</h2>
        <p className="group-foot">Contested sites have been widely criticized for health misinformation. Their claims are labeled so you can check them. Block any you never want used, or block the whole group.</p>
        <div className="card list">
          {sitesByCategory.map(([cat, list]) => [siteTitle[cat], list] as const).map(([title, list]) => {
            const used = list.filter((r) => r.used).length;
            return (
              <details key={title} className="disclosure list-block">
                <summary className="list-row link-row">
                  <span className="row-main"><span>{title}</span><span className="row-sub">{used} of {list.length} used</span></span>
                  <ChevronRight size={18} className="chev" aria-hidden />
                </summary>
                <div className="list nested">{list.map(row)}</div>
              </details>
            );
          })}
        </div>
      </section>
    </div>
  );
}
