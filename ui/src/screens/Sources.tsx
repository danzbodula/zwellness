import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronRight, Download, FlaskConical, Leaf } from "lucide-react";
import { api, message, post, put, type Crawl, type SiteRow, type SourceRow, type Sources as SourcesData, type Status } from "../api";
import { CategoryTag, ErrorText, Group, PageHead, StatusLabel, Toggle, Working, when } from "../ui/kit";

const LEAN_WORDS = ["Conventional only", "Mostly conventional", "Mostly conventional", "Leaning conventional", "Leaning conventional",
  "Balanced", "Leaning holistic", "Leaning holistic", "Mostly holistic", "Mostly holistic", "Holistic only"];

export function Sources() {
  const queries = useQueryClient();
  const sources = useQuery({ queryKey: ["sources"], queryFn: () => api<SourcesData>("/sources") });
  const crawl = useQuery({
    queryKey: ["crawl"], queryFn: () => api<Crawl>("/sites/crawl"),
    refetchInterval: (q) => (q.state.data?.running ? 3000 : false),
  });
  const status = useQuery({ queryKey: ["status"], queryFn: () => api<Status>("/status") });
  const [lean, setLean] = useState<number | null>(null);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);
  useEffect(() => { if (!saved) return; const t = setTimeout(() => setSaved(false), 2500); return () => clearTimeout(t); }, [saved]);
  useEffect(() => { if (sources.data) setLean(sources.data.prefs.lean); }, [sources.data?.prefs.lean]);

  const change = async (body: Record<string, unknown>) => {
    setError("");
    try {
      queries.setQueryData(["sources"], await put<SourcesData>("/sources", body));
      queries.invalidateQueries({ queryKey: ["status"] });
      setSaved(true);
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
        <span className="row-main"><span className="row-title">{r.label}</span>{"searchable" in r && <span className="row-sub">{r.name}</span>}</span>
        <CategoryTag category={r.category} />
        {r.name === "web" && status.data?.web_search !== "ready" ? <StatusLabel tone="neutral">Needs a key to work</StatusLabel>
          : blocked ? <StatusLabel tone="failed">Blocked</StatusLabel>
          : always ? <StatusLabel tone="ok">Always used</StatusLabel>
          : r.weight > 0 ? <StatusLabel tone="ok">Used</StatusLabel>
          : <StatusLabel tone="neutral">Off at this lean</StatusLabel>}
        {blocked || r.weight === 0
          ? <button className="btn btn-plain" onClick={() => change({ allow: r.name })}>Use it</button>
          : <button className="btn btn-destructive" onClick={() => change({ block: r.name })}>Block</button>}
      </div>
    );
  };

  const sitesByCategory = (["holistic", "research", "contested", "conventional", "mixed"] as const)
    .map((cat) => [cat, sources.data.sites.filter((s) => s.category === cat)] as const)
    .filter(([, list]) => list.length > 0);
  const blocked = [...sources.data.sources, ...sources.data.sites].filter((r) => prefs.blocked.includes(r.name));
  const siteTitle: Record<string, string> = {
    holistic: "Holistic sites", research: "Research sites", contested: "Contested sites", conventional: "Conventional sites", mixed: "Mixed sites",
  };

  return (
    <div className="page">
      <PageHead title="Where research comes from" back={{ to: "/library", label: "Library" }} sub="Your own books and saved pages are always used. These settings decide what else research draws on."
        actions={saved ? <StatusLabel tone="ok">Saved</StatusLabel> : undefined} />
      <ErrorText error={error} />

      <section className="group">
        <h2 className="group-title">Holistic lean</h2>
        <div className="card card-pad knob">
          <div className="knob-head"><span className="row-title">{LEAN_WORDS[lean]}</span><span className="mono muted">{lean} of 10</span></div>
          <input type="range" min={0} max={10} step={1} value={lean} aria-label="Holistic lean, 0 to 10" aria-valuetext={LEAN_WORDS[lean]}
            onChange={(e) => setLean(Number(e.target.value))}
            onPointerUp={() => change({ lean })} onKeyUp={() => change({ lean })} />
          <div className="knob-ends"><span><FlaskConical size={14} aria-hidden /> Conventional</span><span>Holistic <Leaf size={14} aria-hidden /></span></div>
        </div>
        <p className="group-foot">Turning it up gives holistic sites more weight. Research databases stay in unless you block them.</p>
      </section>

      <Group title="Sites the directory doesn't know">
        <div className="list-row">
          <span className="row-main">Use unlisted sites<span className="row-sub">Off keeps research to sites the directory knows and has labeled.</span></span>
          <Toggle label="Use unlisted sites" checked={prefs.unknown_sites} onChange={(on) => change({ unknown_sites: on })} />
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
        <h2 className="group-title">Every source and site</h2>
        <p className="group-foot">Contested sites have been widely criticized for health misinformation. They're used only as far as your lean allows, and their claims are labeled so you can check them. Block any you never want used.</p>
        <div className="card list">
          {[["Research sources", sources.data.sources] as const, ...sitesByCategory.map(([cat, list]) => [siteTitle[cat], list] as const)].map(([title, list]) => {
            const used = list.filter((r) => r.weight > 0).length;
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
