import { useEffect, useRef, useState } from "react";
import { Check } from "lucide-react";

/** One stage an answer has reached. The backend reports each as it starts it; none is shown on a timer. */
export type Step = { text: string; at?: string };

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

/** Z Wellness is working, shown the way Claude shows its thinking: each stage it has finished, ticked, and under them
 * the stage it is on now, with the growing leaf, a green light running through its words, and the time so far.
 * Every line is a plain sentence about what is really happening (the developer's decision, 12 November 2026: playful
 * words would confuse a practitioner). `since` is when the work began, in milliseconds. */
export function Thinking({ steps, since }: { steps: Step[]; since: number }) {
  const [now, setNow] = useState(() => Date.now());
  const box = useRef<HTMLDivElement>(null);
  const current = steps[steps.length - 1];
  useEffect(() => { box.current?.scrollIntoView({ block: "nearest", behavior: "smooth" }); }, [steps.length]);
  useEffect(() => {
    const t = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(t);
  }, []);
  const secs = Math.max(0, Math.round((now - since) / 1000));
  return (
    <div className="thinking" role="status" aria-label={`${current.text}. ${took(secs)} so far.`} ref={box}>
      <ol className="thinking-steps">
        {steps.slice(0, -1).map((s, i) => (
          <li key={`${i}-${s.text}`} className="thinking-done">
            <span className="thinking-mark"><Check size={14} strokeWidth={2.6} aria-hidden /></span>
            <span>{s.text}</span>
          </li>
        ))}
        <li key={`now-${steps.length}`} className="thinking-now">
          <span className="thinking-mark"><GrowingLeaf size={24} /></span>
          <span className="thinking-text">{current.text}…</span>
          {secs >= 1 && <span className="thinking-time" aria-hidden="true">{took(secs)}</span>}
        </li>
      </ol>
    </div>
  );
}
