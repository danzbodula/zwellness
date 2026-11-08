# Z Wellness: screen plan and build notes

Styled after Z Studio (`C:\ZStudio\app\web`, read only, never run). It's a new front end only: every screen calls the existing API, and no backend logic moved. The developer approved the plan, the leaf mark and the sage palette on 7 November 2026.

## What carried over from Z Studio

| Z Studio | Z Wellness |
|---|---|
| Vite + React 19 + TypeScript, react-router, TanStack Query | Same, at the same pinned versions |
| `claude-tokens.css` paper-and-ink surfaces on the iOS structure | Rebuilt as `src\styles\tokens.css`, with a sage accent instead of blue |
| Fonts: Figtree (UI), Hanken Grotesk (headings), JetBrains Mono (numbers), bundled through Fontsource | Same. Nothing loads from outside |
| Hairlines instead of shadows, ink primary buttons, radii 10/8/12, the long ease-out | Same |
| Lucide icons | Same |
| A sidebar that gives way on narrow windows | Becomes a top bar of icons under 860 px |
| `PageHead`, `Sheet`, `Segmented`, `Toggle`, `EmptyState`, `Banner`, `StatusBadge`, a quiet progress state | Rewritten small in `src\ui\kit.tsx`, with no CAD code |
| Cube logo, Zed mascot, 3D viewer, terminals, printer, Electron wrapper | Left out. The mark is a sage leaf (`brand\leaf.svg`) |

## On the Mac

It stays in the browser, with no Tauri or Electron wrapper, so it works the same on any computer. The tunnel script opens it in Safari, and **File, Add to Dock** gives it its own window and icon. That works on `127.0.0.1`, because Safari treats it as secure.

## Screens

| Screen | What she does | API |
|---|---|---|
| Sign in | Password, then into the app | `/login`, `/logout` |
| Home | What's waiting (notes, drafts, protocols due, searches), her library at a glance, a quick question box | `/status` |
| Ask | Chat-style questions; the answer with numbered sources and evidence labels, the safety note set apart, "Research this" with the exact words, "Something's wrong" | `/ask`, `/research/proposals`, `/corrections` |
| Notes | List by status, then the review screen: scan on the left with zoom, transcription on the right, words to check listed, `[unclear]` counted; approve, then sort and summarize | `/notes/*` |
| Labs | Paste a report, check every value in a table (values not found in the report are flagged), see where each sits in its range, then interpret | `/labs/*` |
| Protocols | Drafts and the library; New protocol (approve its searches, then it's written); the article; Keep (blocked while claims are flagged, unless she ticks to keep them marked); Disagree (by section, then approve alternative searches and rewrite); Fresh research; Discard | `/protocols/*` |
| Research | Prepare a search, approve or skip each one, and see what past searches found | `/research/proposals/*` |
| Sources | Holistic lean 0–10, unlisted sites on or off, the site article download, block or use each source and site | `/sources`, `/sites/crawl` |
| Memory | Her corrections; add, edit or forget | `/corrections/*` |
| Books | Shelves and what's on them; add a book by its path on the PC | `/books` |
| Settings | Light, dark or automatic; mode and health; sign out | `/status`, `/logout` |

## How it's put together

- Pages use hash routes (`#/protocols`), so they never collide with the backend's own routes (`/protocols`).
- Long work (writing a protocol, reading labs) runs as a backend job, and the page waits on `/jobs/{id}`.
- Questions stay in the page's memory only. Nothing about a patient is stored in the browser. Only the light or dark choice is remembered.
- Text from models and web pages is shown through a small Markdown reader that builds elements and never injects HTML.

## Not done yet

- Uploading a lab PDF or a book from the Mac. Labs are pasted as text, and books are added by a path on the PC.
- Search approvals show source IDs (`pubmed`, `nih_ods`) rather than their friendly names.
- Starting the backend when her account logs in.
