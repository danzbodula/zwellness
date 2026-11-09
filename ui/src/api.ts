/** Talks to the Z Wellness backend. The browser sends her sign-in cookie; nothing here leaves 127.0.0.1. */

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

export const SIGNED_OUT = "momllm-signed-out";

export async function api<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  const res = await fetch(path, {
    method,
    credentials: "same-origin",
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) {
    let detail: unknown;
    try { detail = (await res.json()).detail; } catch { /* not JSON */ }
    if (res.status === 401 && path !== "/login") window.dispatchEvent(new Event(SIGNED_OUT));
    throw new ApiError(res.status, typeof detail === "string" ? detail : "Something went wrong. Please try again.");
  }
  return res.json() as Promise<T>;
}

export const post = <T>(path: string, body: unknown = {}) => api<T>(path, "POST", body);
export const put = <T>(path: string, body: unknown = {}) => api<T>(path, "PUT", body);
export const del = <T>(path: string) => api<T>(path, "DELETE");

/** Long work (writing a protocol, reading labs) runs as a job. This waits for it to finish. */
export async function waitForJob<T>(job: Job, onTick?: (job: Job) => void): Promise<T> {
  let current = job;
  while (current.state === "queued" || current.state === "running") {
    await new Promise((r) => setTimeout(r, 1500));
    current = await api<Job>(`/jobs/${current.id}`);
    onTick?.(current);
  }
  if (current.state === "failed") throw new ApiError(500, current.error ?? "That didn't finish.");
  return current.result as T;
}

export const message = (e: unknown) => (e instanceof Error ? e.message : "Something went wrong.");

// ---- Shapes the backend returns ----

export type Job = { id: string; kind: string; state: "queued" | "running" | "done" | "failed"; error: string | null; result?: unknown };

export type Status = {
  environment: string;
  real_data_allowed: boolean;
  loaded_model: string | null;
  jobs_waiting: number;
  notes: Record<NoteStatus, number>;
  sources: { indexed: number; failed: number };
  protocols: { saved: number; drafts: number; due_for_research: number };
  labs: number;
  corrections: number;
  searches_waiting: number;
  holistic_lean: number;
  web_search: string;
  web_engine: string;
  name?: string;  // the practitioner's first name, for greetings
  site_index: { articles: number; last_download: string | null; downloading: boolean; due: boolean };
};

export type NoteStatus = "new" | "transcribed" | "reviewed" | "categorized" | "summarized" | "failed";
export type Flag = { word: string; reason: string; detail: string };
export type Note = {
  id: string; status: NoteStatus; image: string; created_at: string; updated_at: string;
  category: string | null; client: string; flags: Flag[]; summary: string | null; failure: string | null;
};
export type NoteDetail = Note & { transcription: string };

export type Citation = { number: number; source: string; title: string; page: string; section: string; evidence: string; url: string; excerpt?: string };
export type Answer = {
  answer: string; safety_note: string; covered: boolean; notice: string; citations: Citation[]; uncited: boolean; vetting?: Vetting;
  corrections_applied: string[]; research_requests: string[]; tools_called: string[]; suggested_search: string;
  mode?: "sources" | "web";
  web?: { verdict: "definitive" | "partial" | "none"; settled?: boolean; missing?: string; expandable?: boolean; queries: string[]; rounds: number; elapsed: number };
  web_expanded?: string;
  handout?: string;
  web_save?: import("./screens/WebResearch").SavedPage; crawl_id?: string; web_error?: string; web_url?: string;
};

export type ProtocolSummary = {
  name: string; title: string; topic: string; focus: string; status: string; version: number;
  pending_feedback: string; pending_section: string; update_reason: string; updated_at: string;
  searches: string[]; last_researched: string; changes: string[]; flagged_claims: number;
};
/** One point of an article: its short name, what it says, any dose, and its numbered sources. */
export type ProtocolPoint = { label: string; text: string; dose: string; target?: string; caution?: string; sources: number[]; flags: string[] };
export type SourceKind = "yours" | "holistic" | "research" | "contested" | "conventional";
export type ProtocolSource = { number: number; title: string; url: string; page: string; section: string; evidence: string; kind: SourceKind; excerpt?: string };
export type ProtocolView = {
  glance: ProtocolPoint[];
  sections: { heading: string; note: string; layout: "table" | "list" | "prose" | "steps"; columns?: string[]; points: ProtocolPoint[] }[];
  sources: ProtocolSource[];
  mix: Record<SourceKind, number>;
};
export type ProtocolDetail = ProtocolSummary & { view: ProtocolView; article: string; file: string; versions: number[]; is_draft: boolean };

export type Proposal = {
  id: string; query: string; sources: string[]; build_id: string | null; status: "waiting" | "approved" | "done" | "dismissed" | "reused";
  reused_from?: string | null; created_at: string; results: Record<string, { status: string; reason?: string; titles: string[] }> | null;
};
export type Plan = { build_id: string; proposals: Proposal[] };

export type LabValue = {
  name: string; value: string; unit: string; reference_range: string; position: string; in_source: boolean;
  functional_range?: string; functional?: "" | "below optimal" | "optimal" | "above optimal";
};
export type LabRecord = {
  id: string; status: string; created_at: string; context: string; client: string; values: LabValue[]; interpretation: string;
  safety_note: string; notice: string; citations: Citation[]; flags: string[]; research_suggestions: string[];
  corrections_applied: string[];
};
export type LabListItem = { id: string; status: string; created_at: string; context: string; client: string };

export type ClientSummary = { name: string; notes: number; labs: number; last: string };
export type ClientDetail = { name: string; notes: Note[]; labs: LabListItem[] };

export type Correction = { id: string; topic: string; wrong: string; correct: string; protocol: string | null; created_at: string };

export type Category = "holistic" | "research" | "conventional" | "contested" | "mixed" | "unknown";
export type SourceRow = { name: string; label: string; category: Category; weight: number };
export type SiteRow = SourceRow & { searchable: boolean; level: "reliable" | "general" | null; level_set: boolean };
export type Sources = {
  vetting_on: boolean;
  prefs: { lean: number; blocked: string[]; allowed: string[]; unknown_sites: boolean };
  sources: SourceRow[];
  sites: SiteRow[];
};
export type Crawl = {
  running: boolean; saved: number;
  sites: Record<string, { saved: number; status: string }>;
  index: { pages: number; last_crawl: string | null };
};

export type Book = {
  file: string; title: string; format: string; pages: number; chunks: number; status: string;
  error: string | null; shelf: string; source: string; evidence: string; url: string;
};

export type ChatSummary = { id: string; title: string; updated_at: string; working: boolean };
/** A question whose answer is being written, or stopped before it finished. */
export type ChatWaiting = { id: string; question: string; mode: "sources" | "web"; state: "working" | "interrupted" | "failed"; error: string; created_at: string };
export type ChatTurn = { id: string; question: string; answer: Answer; created_at: string };
export type Chat = ChatSummary & { created_at: string; turns: ChatTurn[]; pending: ChatWaiting[]; checking: boolean };
export type VettedSource = { title: string; url: string; page: string; kind: string; level: string; verdict: string; counted: boolean; quote: string };
export type VettedStatement = {
  text: string; rating: "cross_vetted" | "corroborated" | "single_source" | "disputed" | "not_confirmed" | "not_vetted";
  independent: number; reliable: number; dose: boolean; sources: VettedSource[];
};
export type Vetting = { state: "working" | "done" | "failed" | "interrupted"; summary?: Record<VettedStatement["rating"], number>; statements?: VettedStatement[] };

/** A chosen file as base64, for the upload routes. The browser reads it; nothing is sent until she adds it. */
export function readFile(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(",", 2)[1] ?? "");
    reader.onerror = () => reject(new Error("That file couldn't be read. Try choosing it again."));
    reader.readAsDataURL(file);
  });
}
