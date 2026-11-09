import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { Markdown } from "./Markdown";

/** Prints one piece of text on its own page, away from the app around it. */
export function usePrint() {
  const [text, setText] = useState<string | null>(null);
  useEffect(() => {
    if (text === null) return;
    const done = () => { document.body.classList.remove("printing"); setText(null); };
    document.body.classList.add("printing");
    window.addEventListener("afterprint", done, { once: true });
    window.print();
    return () => window.removeEventListener("afterprint", done);
  }, [text]);
  return {
    print: setText,
    sheet: text === null ? null : createPortal(<div className="print-sheet"><Markdown text={text} /></div>, document.body),
  };
}

/** An answer as plain text for pasting into notes: no bold marks, no source numbers. */
export function plainText(text: string): string {
  return text.replace(/\*\*/g, "").replace(/\s*\[\d+(?:\s*,\s*\d+)*\]/g, "").trim();
}
