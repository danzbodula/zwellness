import { useEffect, useRef, useState } from "react";

// What Z Wellness is doing while it thinks, in Z Studio's way ("Filleting…"): one word, a little playful, here from
// the still room and the clinic instead of the workshop. A long wait moves on to another word. The plain status line
// under it always says what is really happening, so the word is never the only information.
const WORDS = [
  "Steeping", "Infusing", "Decocting", "Simmering", "Macerating", "Tincturing", "Garbling", "Percolating",
  "Distilling", "Foraging", "Wildcrafting", "Leafing through", "Sifting", "Mulling", "Pondering", "Ruminating",
  "Unfurling", "Rooting around", "Gathering", "Pressing", "Grinding", "Brewing", "Taking the pulse",
  "Reading the tongue", "Moving the qi", "Tending the fire", "Sorting the herbs", "Digesting", "Sprouting",
  "Letting it steep", "Consulting the herbal", "Weighing it out",
];
const pick = (not?: string) => {
  const pool = WORDS.filter((w) => w !== not);
  return pool[Math.floor(Math.random() * pool.length)];
};

/** "4s", "1m 05s": how long it's been at it. */
export const took = (s: number) => (s < 60 ? `${s}s` : `${Math.floor(s / 60)}m ${String(s % 60).padStart(2, "0")}s`);

/** The leaf that grows: its outline draws from the stem, the two halves fill, the midrib and veins run out to the
 * tip, it rests, and it draws back. The shapes are the brand mark's own (brand/leaf.svg). All motion is CSS, and
 * reduced motion holds the finished leaf still. */
export function GrowingLeaf({ size = 22 }: { size?: number }) {
  return (
    <svg className="leaf-grow" viewBox="0 0 64 64" width={size} height={size} aria-hidden="true" focusable="false">
      <g className="leaf-sway">
        <path className="leaf-stem" d="M12 52 Q9 56 6 58" pathLength={1} />
        <g className="leaf-blade">
          <path className="leaf-lit" d="M12 52 C8 30 26 10 54 10 Q36 28 12 52 Z" />
          <path className="leaf-shade" d="M12 52 Q36 28 54 10 C56 36 38 56 12 52 Z" />
        </g>
        <path className="leaf-edge" d="M12 52 C8 30 26 10 54 10 C56 36 38 56 12 52 Z" pathLength={1} />
        <path className="leaf-rib" d="M12 52 Q35 29 48 16" pathLength={1} />
        <g className="leaf-veins">
          <path d="M24 39 Q22 31 25 24" />
          <path d="M33 30 Q32 23 36 17" />
          <path d="M27 36 Q35 37 42 33" />
          <path d="M37 25 Q44 26 49 21" />
        </g>
      </g>
    </svg>
  );
}

/** Z Wellness is thinking: the growing leaf, a word that catches the light in step with it, what is really
 * happening in plain words, and the time so far. `since` is when the work began, in milliseconds. */
export function Musing({ label, since }: { label: string; since: number }) {
  const [word, setWord] = useState(() => pick());
  const [now, setNow] = useState(() => Date.now());
  const line = useRef<HTMLDivElement>(null);
  useEffect(() => { line.current?.scrollIntoView({ block: "nearest", behavior: "smooth" }); }, []);
  useEffect(() => {
    const w = window.setInterval(() => setWord((x) => pick(x)), 11_400);  // three turns of the leaf
    const t = window.setInterval(() => setNow(Date.now()), 1000);
    return () => { window.clearInterval(w); window.clearInterval(t); };
  }, []);
  const secs = Math.max(0, Math.round((now - since) / 1000));
  return (
    <div className="musing" role="status" aria-label={label} ref={line}>
      <GrowingLeaf size={26} />
      <span className="musing-text">
        <span className="musing-head">
          <span className="musing-word" key={word} aria-hidden="true">{word}…</span>
          {secs >= 1 && <span className="musing-time" aria-hidden="true">{took(secs)}</span>}
        </span>
        <span className="musing-label">{label}</span>
      </span>
    </div>
  );
}
