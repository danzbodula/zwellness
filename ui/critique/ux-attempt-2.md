# Critic 1 (usefulness and intuitiveness), attempt 2

Fresh subagent, as a holistic nurse on first use, on the practice copy, given attempt 1's issue list. It drove headless Edge through a local test driver that refused every request leaving 127.0.0.1 and the two backend routes that reach the internet. It never pressed Send. Its only blocked request was a click on a source link to an outside site.

**Scores:** usefulness 6, intuitiveness 8. **Overall: 6.**

It finished all six tasks without help. The content held the score down, not the navigation.

## Evidence by task

| Task | Done | Clicks | What held it back |
|---|---|---|---|
| 1. Chamomile question and a follow-up | Yes | ~5 | Only website sources, no book. "Energetics" not answered, and no labeled general answer. Safety note missed the Asteraceae allergy and alcohol in children's tinctures. The app opened on an old chat. |
| 2. Scanned note | Yes | ~7 | Flagged words now select in the text. The summary flagged sertraline with ashwagandha. "Herbal protocol" titles repeat, and "2 words to check" stays after review. |
| 3. Labs for J.T. | Yes | ~7 | The client field works. Functional ranges used for insulin and vitamin D, but TSH 3.9 not mentioned and bars still green. No herbs. "General knowledge:" lines carried citations. |
| 4. Insulin resistance draft | Yes, stopped at searches | ~6 | Raw Markdown in PubMed citations about 8 times, a quercetin paragraph from another topic, sources repeated, and it reads as bullets with a Source line under each. |
| 5. Berberine correction | Yes | ~9 | Would look in Settings first. Duplicate corrections with no warning. No confirmation on edit. |
| 6. Lean and block | Yes | ~5 | No "saved" notice in view. "Holistic only" contradicts "research databases stay in". |

## Attempt 1's issues

Fixed: the protocol draft's checking banner, screens reopening scrolled, progress during waits, "Memory" naming, "Contested" explained, web search "Used", "Which part" placement, navigation size, labs tied to a client.
Partly fixed: labs against functional ranges (no herbs, TSH skipped), holistic sites in disagreement searches (searched on this PC, not listed), `[unclear]` (selectable, but not colored inside the text box).
Still there: answers skip her book, raw Markdown in protocols, duplicate searches in the queue, no "saved" notice in Sources.

## What changed for attempt 3

| Finding | Fix |
|---|---|
| Answers skip her book | Ranking on the question's subject first, then her books (D24, revised). A "General knowledge:" paragraph for any part her sources don't cover. |
| Safety note misses obvious cautions | The system prompt asks for well-known cautions, marked as general knowledge, with plant-family allergies and alcohol in tinctures as examples. |
| Labs: no herbs, TSH skipped, bars green | Functional ranges in config, applied in code, shown as a teal band; every value commented on; herbs always included; a cited line can't also say "General knowledge" (D27). |
| Raw Markdown, repeated sources | Citation titles lose PubMed's brackets on load, a page cited twice under one point is listed once, and articles are rendered fresh. |
| Quercetin paragraph | Stale practice data from before corrections were scoped to their topic. Today's scoring gives that correction zero overlap with insulin resistance. The draft is rewritten. |
| Hard to read (also the developer's own request) | The new protocol page (D26). |
| Duplicate searches | Sent once, reused for every waiting copy; recent words not queued again; one row per set of words. |
| Duplicate corrections | The same words are kept once; a near-copy is shown before saving. Edits keep "What was wrong" and confirm with a notice. |
| Opens on an old chat | Signing in always opens on the greeting. |
| Notes titles and flags | A client field on notes; "words to check" shows only before review. |
| Sources "saved" | A notice that shows wherever she is on the page; the lean's ends say "Strongly". |
| Corrections under Library only | Settings links to Your corrections, Where research comes from, and Books. |
| "Send" looked already chosen | "Send it", with no checkmark. |

**Declined, with reasons:**
- *A client page holding all of a client's notes and labs:* a real feature, but bigger than a critic round. Notes and labs now both carry a client label; a client page is noted for later.
- *Viewing the cited passage inside the app, print or export, and search across chats and notes:* chats already have search. The others are noted for later.
- *A holistic reading in note summaries (the tongue pattern):* summaries record what she wrote. Interpreting a note is a separate job she hasn't asked for.
- *Contested sites still used at the highest lean:* that's what the lean does. Blocking is how she stops one, and the page explains it.
