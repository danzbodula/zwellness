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
    // A table: a header row, then its |---| rule. A model sometimes leaves the rule out, so two rows in a row are a
    // table too, rather than a paragraph of raw pipes.
    if (isRow(line) && i + 1 < lines.length && (isRule(lines[i + 1]) || isRow(lines[i + 1]))) {
      const head = cells(line);
      const rows: string[][] = [];
      i += isRule(lines[i + 1]) ? 2 : 1;
      while (i < lines.length && isRow(lines[i])) { rows.push(cells(lines[i])); i++; }
      out.push(<Table key={`t${i}`} head={head} rows={rows} />);
      continue;
    }
    const note = NOTE.exec(line);
    if (note) {
      const word = (note[1] ?? note[2]).toLowerCase();
      const tone = word === "tip" ? "tip" : "warn";
      const Icon = tone === "tip" ? Lightbulb : AlertTriangle;
      const [rest, next] = continued(lines, i + 1);
      out.push(
        <p key={`n${i}`} className={`md-note md-${tone}`}>
          <Icon size={17} aria-hidden className="md-note-icon" />
          <span><strong>{tone === "tip" ? "Tip" : "Watch out"}:</strong> {inline([line.slice(note[0].length), ...rest].join(" "))}</span>
        </p>,
      );
      i = next;
      continue;
    }
    if (/^\s*\*\*[^*]+\*\*:?\s*$/.test(line)) {  // a bold line on its own is a small heading, as Claude writes them
      out.push(<h4 key={`h${i}`} className="md-subhead">{line.trim().replace(/^\*\*|\*\*:?$/g, "").replace(/:$/, "")}</h4>);
      i++;
      continue;
    }
    if (/^\s*([-*•])\s+/.test(line) || /^\s*\d+[.)]\s+/.test(line)) {
      const ordered = /^\s*\d+[.)]\s+/.test(line);
      const marker = ordered ? /^\s*\d+[.)]\s+/ : /^\s*([-*•])\s+/;
      const first = ordered ? Number(/\d+/.exec(line)?.[0] ?? 1) : 1;
      const items: ReactNode[] = [];
      while (i < lines.length && marker.test(lines[i])) {
        const indent = /^\s{2,}/.test(lines[i]);
        // A wrapped line belongs to the item above it, not to a new paragraph.
        const [rest, next] = continued(lines, i + 1);
        const body = [lines[i].replace(marker, ""), ...rest].join(" ");
        items.push(<li key={i} className={indent ? "sub" : ""}>{labelled(body)}</li>);
        i = next;
        // A blank line between numbered steps doesn't end the list, so it keeps counting instead of restarting at 1.
        if (ordered && i + 1 < lines.length && !lines[i]?.trim() && marker.test(lines[i + 1])) i++;
      }
      out.push(ordered ? <ol key={`l${i}`} start={first}>{items}</ol> : <ul key={`l${i}`}>{items}</ul>);
      continue;
    }
    // A paragraph: its lines join with spaces, as Markdown does, instead of hard breaks mid-sentence.
    const [para, next] = continued(lines, i + 1);
    i = next;
    const text = [line, ...para].join(" ");
    const general = GENERAL.test(text);
    out.push(<p key={`p${i}`} className={general ? "md-general" : undefined}>{labelled(text)}</p>);
  }
  return out;
}

/** A line that starts a new block: a heading, a list item, a table row, a caution or tip, or a bold heading. */
function startsBlock(line: string): boolean {
  return /^(#{1,4})\s|^\s*([-*•]|\d+[.)])\s+/.test(line) || NOTE.test(line) || isRow(line)
    || /^\s*\*\*[^*]+\*\*:?\s*$/.test(line);
}

/** The lines after `from` that continue the block above (until a blank line or a new block), and where they stop. */
function continued(lines: string[], from: number): [string[], number] {
  const rest: string[] = [];
  let i = from;
  while (i < lines.length && lines[i].trim() && !startsBlock(lines[i])) {
    rest.push(lines[i].trim());
    i++;
  }
  return [rest, i];
}

// A caution or a tip on its own line, as Z Studio's replies write them: a caution is the one boxed thing.
// Only the label is matched ("Watch out:", "**Watch out:**" or "**Watch out**:"), never the "**" that opens the next
// bold word: eating that marker once left a stray "**" and paired every later bold wrongly.
const NOTE = /^\s*(?:\*\*(watch out|caution|careful|warning|tip)\s*(?::\s*\*\*|\*\*\s*:)|(watch out|caution|careful|warning|tip)\s*:)\s*/i;

const isRow = (s: string) => /^\s*\|.*\|\s*$/.test(s);
// Lenient on purpose: a small model sometimes drops a pipe inside the separator row, and the table is still
// readable once the header has set the columns.
const isRule = (s: string) => /^\s*\|?[\s:|-]+\|?\s*$/.test(s) && s.includes("-");
const cells = (row: string) => row.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => c.trim());

/** A comparison or a list of named things, as a table. The first column names each row, so it reads as a label. */
function Table({ head, rows }: { head: string[]; rows: string[][] }) {
  // A row with more cells than its header widens the table rather than losing what it says; empty trailing columns
  // (a stray closing pipe) are dropped so nothing hangs off the edge.
  const width = Math.max(head.length, ...rows.map((r) => r.length));
  const used = Array.from({ length: width }, (_, c) => !!head[c]?.trim() || rows.some((r) => r[c]?.trim()));
  const columns = used.map((u, c) => (u ? c : -1)).filter((c) => c >= 0);
  return (
    <div className="md-table-wrap">
      <table className="md-table">
        <thead><tr>{columns.map((c) => <th key={c} scope="col">{inline(head[c] ?? "")}</th>)}</tr></thead>
        <tbody>
          {rows.map((r, n) => (
            <tr key={n}>{columns.map((c) => c === columns[0]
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

/** Bold the way models actually write it: "***x***" and "__x__" are bold too, and a line whose "**" markers don't
 * pair loses them, so a stray "**" never shows. */
function evenBold(text: string): string {
  const unified = text.replace(/\*\*\*([^*\n]+)\*\*\*/g, "**$1**").replace(/(^|[^\w])__([^_\n]+)__(?=[^\w]|$)/g, "$1**$2**");
  return (unified.match(/\*\*/g) ?? []).length % 2 ? unified.replace(/\*\*/g, "") : unified;
}

export function inline(text: string): ReactNode[] {
  // Citation marks next to each other ("[7][5]") become one run, and the run keeps the word before it and the
  // punctuation after it on the same line, so a lone "." never wraps onto a line of its own.
  const parts = evenBold(text).replace(/\](\s*)\[(?=\d)/g, ", ").replace(/\s+(?=\[\d+(?:\s*,\s*\d+)*\](?!\())/g, " ").split(INLINE);
  return parts.map((part, n) => {
    if (!part) return null;
    if (part.startsWith("**") && part.endsWith("**")) return <strong key={n}>{part.slice(2, -2)}</strong>;
    if (part.startsWith("`") && part.endsWith("`")) return <code key={n}>{part.slice(1, -1)}</code>;
    const cite = CITE.exec(part);
    if (cite) {
      const punct = /^[.,;:!?)]+/.exec(parts[n + 1] ?? "")?.[0] ?? "";
      if (punct) parts[n + 1] = parts[n + 1].slice(punct.length);
      return <span key={n} className="cite-run"><Cite numbers={cite[1].split(",").map((x) => Number(x.trim()))} />{punct}</span>;
    }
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
