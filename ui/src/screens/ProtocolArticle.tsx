import { useState } from "react";
import { TriangleAlert } from "lucide-react";
import type { ProtocolPoint, ProtocolSource, ProtocolView, SourceKind } from "../api";
import { CitedPlace, EvidenceTag, Passage } from "../ui/kit";
import { inline } from "../ui/Markdown";

// A protocol as she reads it: what matters most at the top, named points laid out as tables, one small numbered mark
// per source beside each point, and the sources listed once at the end. Everything here is worked out by the
// backend from the checked article; nothing on this page is drawn or summarized by the model in the browser.

const KIND_NAME: Record<SourceKind, string> = {
  yours: "Your books and pages", holistic: "Holistic", research: "Research", contested: "Contested", conventional: "Conventional",
};
const KIND_ORDER: SourceKind[] = ["yours", "holistic", "research", "contested", "conventional"];
const LONG_LIST = 5; // longer lists show this many, then "Show the other N"
const MIN_LABEL_SHARE = 0.1; // a block narrower than this prints no share; the table view still has it

/** Column names for the tables, by section. Other table sections get the plain pair. */
const COLUMNS: Record<string, [string, string]> = {
  "Herbs and supplements": ["Herb or supplement", "Why and how"],
  "Labs and markers": ["Marker", "What it tells you"],
  "Safety and interactions": ["Watch for", "Caution"],
};

export function sectionId(heading: string): string {
  return `section-${heading.toLowerCase().replace(/[^a-z0-9]+/g, "-")}`;
}

/** The checker's flags, in plain words. */
export function flagText(flag: string): string {
  if (flag === "no_citation") return "no source given";
  if (flag === "changes_medication") return "it changes a prescription drug, so check it against the client's medicines first";
  const dose = /^dose_not_in_source:\s*(.*)$/.exec(flag);
  if (dose) return `${dose[1]} isn't in its cited source`;
  const uncited = /^dose_uncited:\s*(.*)$/.exec(flag);
  if (uncited) return `${uncited[1]} has no source cited for it`;
  const product = /^names_product:\s*(.*)$/.exec(flag);
  return product ? `names a product, ${product[1]}. Name the herbs or nutrients in it instead` : flag;
}

function scrollTo(id: string) {
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  document.getElementById(id)?.scrollIntoView({ behavior: reduce ? "auto" : "smooth", block: "center" });
}

function SourceMarks({ numbers, sources }: { numbers: number[]; sources: ProtocolSource[] }) {
  if (!numbers.length) return null;
  return (
    <span className="src-marks">
      {numbers.map((n) => {
        const s = sources[n - 1];
        return (
          <button key={n} type="button" className="src-mark" onClick={() => scrollTo(`source-${n}`)}
            title={s ? s.title : undefined} aria-label={s ? `Source ${n}: ${s.title}` : `Source ${n}`}>{n}</button>
        );
      })}
    </span>
  );
}

function CheckMark({ flags }: { flags: string[] }) {
  if (!flags.length) return null;
  return <span className="check-mark"><TriangleAlert size={14} aria-hidden />Check: {flags.map(flagText).join("; ")}</span>;
}

/** A point inside a paragraph reads as a sentence: "Look: for signs…" becomes "Look for signs…", and a named point
 * keeps its name as the sentence's subject, not a bold label. */
function proseSentence(p: ProtocolPoint): string {
  if (!p.label) return p.text;
  return /^[a-z]/.test(p.text) ? `${p.label} ${p.text}` : `${p.label}: ${p.text}`;
}

function PointText({ point }: { point: ProtocolPoint }) {
  return <>{point.label && <b>{point.label}: </b>}{inline(point.text)}</>;
}

/** The whole protocol in a few lines (what it is, first steps, key herbs, key test), each tied to the sources of the
 * points it sums up. A closing "Watch out" is the one caution that changes what she'd do, set apart as Z Studio sets
 * cautions apart. */
function Glance({ points, sources }: { points: ProtocolPoint[]; sources: ProtocolSource[] }) {
  const isCaution = (p: ProtocolPoint) => /^(watch out|caution)$/i.test(p.label);
  const lines = points.filter((p) => !isCaution(p));
  const cautions = points.filter(isCaution);
  return (
    <section className="card glance" aria-labelledby="glance-title">
      <h2 id="glance-title" className="glance-title">Summary</h2>
      <dl className="summary-list">
        {lines.map((p, i) => (
          <div key={i} className={`summary-row${p.flags.length ? " flagged" : ""}`}>
            <dt>{p.label || "Also"}</dt>
            <dd>
              {inline(p.text)} <SourceMarks numbers={p.sources} sources={sources} />
              <CheckMark flags={p.flags} />
            </dd>
          </div>
        ))}
      </dl>
      {cautions.map((p, i) => (
        <p key={i} className="md-note md-warn glance-caution">
          <TriangleAlert size={17} aria-hidden className="md-note-icon" />
          <span><strong>Watch out:</strong> {inline(p.text)} <SourceMarks numbers={p.sources} sources={sources} /></span>
        </p>
      ))}
    </section>
  );
}

/** How many of its sources are hers, holistic, research and so on: one bar split by kind (a tall segmented bar). */
function SourceMix({ mix }: { mix: Record<SourceKind, number> }) {
  const [focus, setFocus] = useState<SourceKind | null>(null);
  const total = KIND_ORDER.reduce((n, k) => n + (mix[k] ?? 0), 0);
  if (!total) return null;
  const parts = KIND_ORDER.filter((k) => (mix[k] ?? 0) > 0);
  const pct = (k: SourceKind) => Math.round(((mix[k] ?? 0) / total) * 100);
  const words = (k: SourceKind) => `${KIND_NAME[k]}: ${mix[k]} of ${total} ${total === 1 ? "source" : "sources"}, ${pct(k)}%`;
  let start = 0;
  const offsets = parts.map((k) => { const at = start; start += (mix[k] / total) * 100; return at; });

  return (
    <section className="card card-pad mix" aria-labelledby="mix-title">
      <div className="mix-head">
        <h2 id="mix-title" className="mix-title">What it rests on</h2>
        <span className="footnote muted">{total} {total === 1 ? "source" : "sources"}</span>
      </div>
      <div className="mix-bar" role="group" aria-label={`Sources by kind. ${parts.map(words).join(". ")}.`}>
        {parts.map((k) => (
          <div key={k} className={`mix-part viz-${k}`} style={{ flexGrow: mix[k] }} tabIndex={0} aria-label={words(k)}
            onMouseEnter={() => setFocus(k)} onMouseLeave={() => setFocus(null)} onFocus={() => setFocus(k)} onBlur={() => setFocus(null)}>
            {mix[k] / total >= MIN_LABEL_SHARE && <span className="mix-share">{pct(k)}%</span>}
          </div>
        ))}
        {focus && (
          <div className="mix-tip" role="tooltip"
            style={{ left: `${offsets[parts.indexOf(focus)] + (mix[focus] / total) * 50}%` }}>
            {words(focus)}
          </div>
        )}
      </div>
      <ul className="mix-legend" aria-hidden>
        {parts.map((k) => <li key={k}><span className={`swatch viz-${k}`} />{KIND_NAME[k]}</li>)}
      </ul>
      <details className="disclosure mix-table">
        <summary>Show as a table</summary>
        <table>
          <thead><tr><th>Kind of source</th><th className="num">Sources</th><th className="num">Share</th></tr></thead>
          <tbody>{parts.map((k) => <tr key={k}><td>{KIND_NAME[k]}</td><td className="num">{mix[k]}</td><td className="num">{pct(k)}%</td></tr>)}</tbody>
        </table>
      </details>
    </section>
  );
}

function SectionBlock({ section, sources }: { section: ProtocolView["sections"][number]; sources: ProtocolSource[] }) {
  const [all, setAll] = useState(false);
  const { heading, note, layout, points } = section;
  const flagged = points.filter((p) => p.flags.length).length;
  const head = (
    <div className="group-head">
      <h2 className="group-title">{heading}</h2>
      {flagged > 0 && <span className="footnote text-attention">{flagged} to check</span>}
    </div>
  );

  if (!points.length) {
    return <section className="group" id={sectionId(heading)}>{head}<div className="card card-pad muted">{note || "Nothing was written for this part."}</div></section>;
  }

  if (layout === "prose") {
    // A short paragraph: the points read on as sentences, each with its own source marks.
    return (
      <section className="group" id={sectionId(heading)}>
        {head}
        <div className="card card-pad prose">
          <p>
            {points.map((p, i) => (
              <span key={i} className={p.flags.length ? "flagged" : undefined}>
                {i > 0 && " "}{inline(proseSentence(p))} <SourceMarks numbers={p.sources} sources={sources} />
                <CheckMark flags={p.flags} />
              </span>
            ))}
          </p>
        </div>
      </section>
    );
  }

  if (layout === "steps") {
    return (
      <section className="group" id={sectionId(heading)}>
        {head}
        <ol className="card steps">
          {points.map((p, i) => (
            <li key={i} className={p.flags.length ? "flagged" : undefined}>
              <span className="step-num" aria-hidden>{i + 1}</span>
              <span className="step-body">
                {p.label && <b className="step-label">{p.label}</b>}
                <span className="step-why">{inline(p.text)} <SourceMarks numbers={p.sources} sources={sources} /></span>
                <CheckMark flags={p.flags} />
              </span>
            </li>
          ))}
        </ol>
      </section>
    );
  }

  if (layout === "table") {
    const named = section.columns?.length ? section.columns : COLUMNS[heading] ?? ["What", "Details"];
    // A column for each labelled part a point carries, shown only when some row fills it.
    const extra = (["target", "dose", "caution"] as const).filter((k) => points.some((p) => p[k]));
    const extraName = (k: (typeof extra)[number]) =>
      named.find((n) => (k === "target" ? /target|range/i : k === "dose" ? /dose/i : /watch|caution/i).test(n))
      ?? { target: "Target", dose: "Dose", caution: "Watch out" }[k];
    const text = named.find((n, i) => i > 0 && !/target|range|dose|watch|caution/i.test(n)) ?? "Details";
    return (
      <section className="group" id={sectionId(heading)}>
        {head}
        <div className="card table-card">
          <table className="ptable">
            <thead><tr><th>{named[0]}</th><th>{text}</th>{extra.map((k) => <th key={k} className={`${k}-col`}>{extraName(k)}</th>)}<th className="src-col">Sources</th></tr></thead>
            <tbody>
              {points.map((p, i) => (
                <tr key={i} className={p.flags.length ? "flagged" : undefined}>
                  <th scope="row">{p.label || "—"}</th>
                  <td>{inline(p.text)}<CheckMark flags={p.flags} /></td>
                  {extra.map((k) => (
                    <td key={k} className={k}>{p[k] ? (k === "caution" ? inline(p[k]!) : <span className="figure">{inline(p[k]!)}</span>) : <span className="muted">—</span>}</td>
                  ))}
                  <td className="src-col"><SourceMarks numbers={p.sources} sources={sources} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    );
  }

  const shown = all ? points : points.slice(0, LONG_LIST);
  return (
    <section className="group" id={sectionId(heading)}>
      {head}
      <ul className="card points">
        {shown.map((p, i) => (
          <li key={i} className={p.flags.length ? "flagged" : undefined}>
            <span><PointText point={p} /> <SourceMarks numbers={p.sources} sources={sources} /></span>
            <CheckMark flags={p.flags} />
          </li>
        ))}
        {points.length > LONG_LIST && (
          <li className="points-more">
            <button className="btn btn-plain" onClick={() => setAll(!all)} aria-expanded={all}>
              {all ? "Show fewer" : `Show the other ${points.length - LONG_LIST}`}
            </button>
          </li>
        )}
      </ul>
    </section>
  );
}

export function ProtocolArticle({ view }: { view: ProtocolView }) {
  const withPoints = view.sections.filter((s) => s.points.length);
  return (
    <div className="protocol">
      {view.glance.length > 0 && <Glance points={view.glance} sources={view.sources} />}
      <SourceMix mix={view.mix} />
      {withPoints.length > 1 && (
        <nav className="toc" aria-label="Sections">
          {view.sections.map((s) => (
            <button key={s.heading} type="button" className="chip" onClick={() => scrollTo(sectionId(s.heading))}>
              {s.heading}<span className="chip-count">{s.points.length}</span>
            </button>
          ))}
        </nav>
      )}
      {view.sections.map((s) => <SectionBlock key={s.heading} section={s} sources={view.sources} />)}
      {view.sources.length > 0 && (
        <section className="group" aria-labelledby="sources-title">
          <h2 id="sources-title" className="group-title">Sources</h2>
          <ol className="card list source-list">
            {view.sources.map((s) => (
              <li key={s.number} id={`source-${s.number}`} className="list-row">
                <span className="source-num">{s.number}</span>
                <span className="row-main">
                  <span>{s.url ? <a href={s.url} target="_blank" rel="noopener noreferrer">{s.title}</a> : s.title}<CitedPlace page={s.page} section={s.section} title={s.title} /></span>
                  <Passage texts={[s.excerpt]} />
                </span>
                <EvidenceTag label={s.evidence} />
              </li>
            ))}
          </ol>
        </section>
      )}
    </div>
  );
}
