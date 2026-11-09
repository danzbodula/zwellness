import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api";
import { ErrorText, PageHead, Working } from "../ui/kit";

type Card = { name: string; aliases: string[]; topics: string[]; text: string; cautions: { kind: string; text: string }[] };

/** Type an herb or a condition and its usual dose is there at once. Nothing is searched and no model runs. */
export function Doses() {
  const reference = useQuery({ queryKey: ["reference"], queryFn: () => api<{ label: string; entries: Card[] }>("/reference") });
  const [words, setWords] = useState("");
  const shown = useMemo(() => {
    const q = words.trim().toLowerCase();
    const all = reference.data?.entries ?? [];
    return q ? all.filter((c) => [c.name, ...c.aliases, ...c.topics].some((n) => n.toLowerCase().includes(q))) : all;
  }, [reference.data, words]);

  return (
    <div className="page">
      <PageHead title="Dose lookup" back={{ to: "/library", label: "Library" }} sub={reference.data?.label} />
      <input className="input dose-search" type="search" value={words} onChange={(e) => setWords(e.target.value)}
        placeholder="An herb, nutrient, formula or condition" aria-label="Find a dose" autoFocus />
      {reference.isPending && <Working label="Opening the reference" />}
      <ErrorText error={reference.error} />
      {reference.data && !shown.length && <p className="muted">Nothing in the reference for that yet.</p>}
      <div className="dose-list">
        {shown.map((c) => (
          <section className="dose-card" key={c.name}>
            <h2>{c.name}</h2>
            <p>{c.text}</p>
            {c.cautions.length > 0 && <ul>{c.cautions.map((w) => <li key={w.text}><strong>{w.kind}:</strong> {w.text}</li>)}</ul>}
          </section>
        ))}
      </div>
    </div>
  );
}
