import { createContext, Fragment, useContext, type ReactNode } from "react";
import { AlertTriangle, Lightbulb } from "lucide-react";

/** A small Markdown reader for answers and protocol articles: headings, lists, bold, italics and links.
 * It builds React elements and never injects HTML, so text from a model or a web page can't run as code. */
/** Where a citation mark like [2] takes her: the source it numbers. Without one, marks stay plain text. */
const CiteContext = createContext<((n: number) => void) | null>(null);

// Pages are sometimes read as Latin-1 and copied into the writer's Markdown. Turn the common sequences back
// into the dash, apostrophe and quotation marks they were, so a dose range reads 300–400 mg.
const MOJIBAKE: [RegExp, string][] = [
  [/â/g, "–"], [/â/g, "—"], [/â/g, "’"], [/â/g, "‘"],
  [/â/g, "“"], [/â/g, "”"], [/â¦/g, "…"], [/Â /g, " "],
];

export function cleanText(text: string): string {
  return MOJIBAKE.reduce((s, [bad, good]) => s.replace(bad, good), text);
}

export function Markdown({ text, className = "", onCite }: { text: string; className?: string; onCite?: (n: number) => void }) {
  return <CiteContext.Provider value={onCite ?? null}><div className={`md ${className}`}>{blocks(cleanText(text))}</div></CiteContext.Provider>;
}

/** The same citation mark the protocol article uses: a small sage number that jumps to its source. */
function Cite({ numbers }: { numbers: number[] }) {
  const go = useContext(CiteContext);
  if (!go) return <>{`[${numbers.join(", ")}]`}</>;
  return (
    <span className="src-marks">
      {numbers.map((n) => <button key={n} type="button" className="src-mark" onClick={() => go(n)} aria-label={`Source ${n}`}>{n}</button>)}
    </span>
  );
}

function blocks(text: string): ReactNode[] {
  const out: ReactNode[] = [];
  const lines = text.replace(/\r\n/g, "\n").split("\n");
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    const heading = /^(#{1,4})\s+(.*)$/.exec(line);
    if (!line.trim()) { i++; continue; }
    if (heading) {
      // "#" and "##" are both section titles here: the page heading already holds the title.
      const Tag = (heading[1].length <= 2 ? "h2" : "h3") as "h2";
      out.push(<Tag key={i}>{inline(heading[2])}</Tag>);
      i++;
      continue;
    }
    if (isRow(line) && i + 1 < lines.length && isRule(lines[i + 1])) {
      const head = cells(line);
      const rows: string[][] = [];
      i += 2;
      while (i < lines.length && isRow(lines[i])) { rows.push(cells(lines[i])); i++; }
      out.push(<Table key={`t${i}`} head={head} rows={rows} />);
      continue;
    }
    const note = NOTE.exec(line);
    if (note) {
      const word = note[1].toLowerCase();
      const tone = word === "tip" ? "tip" : "warn";
      const Icon = tone === "tip" ? Lightbulb : AlertTriangle;
      out.push(
        <p key={`n${i}`} className={`md-note md-${tone}`}>
          <Icon size={17} aria-hidden className="md-note-icon" />
          <span><strong>{tone === "tip" ? "Tip" : "Watch out"}:</strong> {inline(line.slice(note[0].length))}</span>
        </p>,
      );
      i++;
      continue;
    }
    if (/^\s*\*\*[^*]+\*\*:?\s*$/.test(line)) {  // a bold line on its own is a small heading, as Claude writes them
      out.push(<h4 key={`h${i}`} className="md-subhead">{line.trim().replace(/^\*\*|\*\*:?$/g, "").replace(/:$/, "")}</h4>);
      i++;
      continue;
    }
    if (/^\s*([-*•])\s+/.test(line) || /^\s*\d+[.)]\s+/.test(line)) {
      const ordered = /^\s*\d+[.)]\s+/.test(line);
      const items: ReactNode[] = [];
      while (i < lines.length && (ordered ? /^\s*\d+[.)]\s+/ : /^\s*([-*•])\s+/).test(lines[i])) {
        const body = lines[i].replace(ordered ? /^\s*\d+[.)]\s+/ : /^\s*([-*•])\s+/, "");
        const indent = /^\s{2,}/.test(lines[i]);
        items.push(<li key={i} className={indent ? "sub" : ""}>{labelled(body)}</li>);
        i++;
      }
      out.push(ordered ? <ol key={`l${i}`}>{items}</ol> : <ul key={`l${i}`}>{items}</ul>);
      continue;
    }
    const para: string[] = [];
    while (i < lines.length && lines[i].trim() && !/^(#{1,4})\s|^\s*([-*•]|\d+[.)])\s+/.test(lines[i]) && !NOTE.test(lines[i]) && !isRow(lines[i])) {
      para.push(lines[i]);
      i++;
    }
    const general = GENERAL.test(para[0] ?? "");
    out.push(
      <p key={`p${i}`} className={general ? "md-general" : undefined}>
        {para.map((p, n) => <Fragment key={n}>{n > 0 && <br />}{n === 0 ? labelled(p) : inline(p)}</Fragment>)}
      </p>,
    );
  }
  return out;
}

// A caution or a tip on its own line, as Z Studio's replies write them: a caution is the one boxed thing.
const NOTE = /^\s*(?:\*\*)?(watch out|caution|careful|warning|tip)(?:\*\*)?\s*:\s*(?:\*\*)?\s*/i;

const isRow = (s: string) => /^\s*\|.*\|\s*$/.test(s);
// Lenient on purpose: a small model sometimes drops a pipe inside the separator row, and the table is still
// readable once the header has set the columns.
const isRule = (s: string) => /^\s*\|?[\s:|-]+\|?\s*$/.test(s) && s.includes("-");
const cells = (row: string) => row.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => c.trim());

/** A comparison or a list of named things, as a table. The first column names each row, so it reads as a label. */
function Table({ head, rows }: { head: string[]; rows: string[][] }) {
  return (
    <div className="md-table-wrap">
      <table className="md-table">
        <thead><tr>{head.map((h, n) => <th key={n} scope="col">{inline(h)}</th>)}</tr></thead>
        <tbody>
          {rows.map((r, n) => (
            <tr key={n}>{head.map((_, c) => c === 0
              ? <th key={c} scope="row">{inline(r[c] ?? "")}</th>
              : <td key={c}>{labelled(r[c] ?? "")}</td>)}</tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// What isn't from her sources is labeled "General knowledge:" by the model. The label is shown as a tag, so it
// can't be missed.
const GENERAL = /^\s*(\*\*)?General knowledge:(\*\*)?\s*/i;

const GENERAL_ANYWHERE = /\s*(?:\*\*)?General knowledge:(?:\*\*)?\s*/i;

function labelled(text: string): ReactNode[] {
  const at = text.search(GENERAL_ANYWHERE);
  if (at < 0) return inline(text);
  const before = text.slice(0, at);
  const after = text.slice(at).replace(GENERAL_ANYWHERE, "");
  return [...inline(before), before.trim() ? " " : "", <span key="g" className="tag tag-general">General knowledge</span>, " ", ...inline(after)];
}

const INLINE = /(\*\*[^*]+\*\*|\[[^\]]+\]\(https?:\/\/[^)\s]+\)|\[\d+(?:\s*,\s*\d+)*\](?!\()|https?:\/\/[^\s)<>]+|\*[^*\s][^*]*\*|`[^`]+`)/g;
const CITE = /^\[(\d+(?:\s*,\s*\d+)*)\]$/;

export function inline(text: string): ReactNode[] {
  return text.split(INLINE).map((part, n) => {
    if (!part) return null;
    if (part.startsWith("**") && part.endsWith("**")) return <strong key={n}>{part.slice(2, -2)}</strong>;
    if (part.startsWith("`") && part.endsWith("`")) return <code key={n}>{part.slice(1, -1)}</code>;
    const cite = CITE.exec(part);
    if (cite) return <Cite key={n} numbers={cite[1].split(",").map((x) => Number(x.trim()))} />;
    const link = /^\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)$/.exec(part);
    if (link) return <a key={n} href={link[2]} target="_blank" rel="noopener noreferrer">{link[1]}</a>;
    if (/^https?:\/\//.test(part)) return <a key={n} href={part} target="_blank" rel="noopener noreferrer">{shortUrl(part)}</a>;
    if (part.startsWith("*") && part.endsWith("*") && part.length > 2) return <em key={n}>{part.slice(1, -1)}</em>;
    return <Fragment key={n}>{part}</Fragment>;
  });
}

function shortUrl(url: string): string {
  try {
    const u = new URL(url);
    return u.hostname.replace(/^www\./, "") + (u.pathname.length > 1 ? u.pathname.slice(0, 28) + (u.pathname.length > 28 ? "…" : "") : "");
  } catch {
    return url;
  }
}
