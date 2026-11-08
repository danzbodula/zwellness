import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { api, message, post, put, type Crawl, type SiteRow, type SourceRow, type Sources as SourcesData } from "../api";
import { CategoryPill, ErrorText, Group, PageHead, StatusLabel, Toggle, Working, when } from "../ui/kit";

const LEAN_WORDS = ["Conventional only", "Mostly conventional", "Mostly conventional", "Leaning conventional", "Leaning conventional",
  "Balanced", "Leaning holistic", "Leaning holistic", "Mostly holistic", "Mostly holistic", "Holistic only"];

export function Sources() {
  const queries = useQueryClient();
  const sources = useQuery({ queryKey: ["sources"], queryFn: () => api<SourcesData>("/sources") });
  const crawl = useQuery({
    queryKey: ["crawl"], queryFn: () => api<Crawl>("/sites/crawl"),
    refetchInterval: (q) => (q.state.data?.running ? 3000 : false),
  });
  const [lean, setLean] = useState<number | null>(null);
  const [error, setError] = useState("");
  useEffect(() => { if (sources.data) setLean(sources.data.prefs.lean); }, [sources.data?.prefs.lean]);

  const change = async (body: Record<string, unknown>) => {
    setError("");
    try {
      queries.setQueryData(["sources"], await put<SourcesData>("/sources", body));
      queries.invalidateQueries({ queryKey: ["status"] });
    } catch (e) { setError(message(e)); }
  };
  const startCrawl = async () => {
    setError("");
    try { queries.setQueryData(["crawl"], await post<Crawl>("/sites/crawl", {})); } catch (e) { setError(message(e)); }
  };

  if (sources.isPending || lean === null) return <div className="page"><Working label="Loading your sources" /></div>;
  if (sources.isError || !sources.data) return <div className="page"><ErrorText error={sources.error} /></div>;
  const { prefs } = sources.data;
  const c = crawl.data;

  const row = (r: SourceRow | SiteRow) => {
    const blocked = prefs.blocked.includes(r.name);
    const always = prefs.allowed.includes(r.name);
    return (
      <div key={r.name} className="list-row">
        <span className="row-main"><b>{r.label}</b><span className="row-sub mono">{"searchable" in r ? r.name : ""}</span></span>
        <CategoryPill category={r.category} />
        {blocked ? <StatusLabel tone="failed">Blocked</StatusLabel>
          : always ? <StatusLabel tone="ok">Always used</StatusLabel>
          : r.weight > 0 ? <StatusLabel tone="ok">Used</StatusLabel>
          : <StatusLabel tone="neutral">Off by your setting</StatusLabel>}
        {blocked || r.weight === 0
          ? <button className="btn btn-plain" onClick={() => change({ allow: r.name })}>Use it</button>
          : <button className="btn btn-plain btn-danger" onClick={() => change({ block: r.name })}>Block</button>}
      </div>
    );
  };

  const sitesByCategory = ["holistic", "research", "contested", "conventional", "mixed"]
    .map((cat) => [cat, sources.data.sites.filter((s) => s.category === cat)] as const)
    .filter(([, list]) => list.length > 0);

  return (
    <div className="page">
      <PageHead title="Sources" sub="Choose where research comes from. Your books and saved pages are always used." />
      <ErrorText error={error} />

      <Group title="Holistic lean" foot="Holistic sites get more weight as you turn it up. Research databases are always included unless you block them.">
        <div className="card-pad knob">
          <div className="knob-head"><b>{LEAN_WORDS[lean]}</b><span className="mono muted">{lean} / 10</span></div>
          <input type="range" min={0} max={10} step={1} value={lean} aria-label="Holistic lean, 0 to 10"
            onChange={(e) => setLean(Number(e.target.value))}
            onPointerUp={() => change({ lean })} onKeyUp={() => change({ lean })} />
          <div className="knob-ends"><span>Conventional</span><span>Holistic</span></div>
        </div>
      </Group>

      <Group title="Sites that aren't in the directory">
        <div className="list-row">
          <span className="row-main">Use unlisted sites<span className="row-sub">Off keeps research to sites the directory knows and has labeled.</span></span>
          <Toggle label="Use unlisted sites" checked={prefs.unknown_sites} onChange={(on) => change({ unknown_sites: on })} />
        </div>
      </Group>

      <Group title="Holistic site articles on this PC"
        foot="Downloads articles from the holistic sites so they can be searched here without sending anything. It sends no search words, and it follows each site's rules for automated visitors.">
        <div className="card-pad">
          {c && (
            <p><b className="num">{c.index.pages.toLocaleString()}</b> articles · last updated {when(c.index.last_crawl)}</p>
          )}
          {c?.running ? (
            <>
              <Working label={`Downloading: ${c.saved.toLocaleString()} new so far`} />
              <ul className="crawl-sites">
                {Object.entries(c.sites).map(([site, s]) => <li key={site}><span className="mono small">{site}</span> <span className="muted small">{s.status}, {s.saved} new</span></li>)}
              </ul>
            </>
          ) : (
            <button className="btn btn-tinted" onClick={startCrawl}><Download size={15} /> Update the articles</button>
          )}
        </div>
      </Group>

      <Group title="Research sources">
        <div className="list">{sources.data.sources.map(row)}</div>
      </Group>

      {sitesByCategory.map(([cat, list]) => (
        <Group key={cat} title={`${cat[0].toUpperCase()}${cat.slice(1)} sites`}>
          <div className="list">{list.map(row)}</div>
        </Group>
      ))}
    </div>
  );
}
