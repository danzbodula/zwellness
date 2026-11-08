# Slimming critic, 7 November 2026

Fresh subagent, judging from screenshots of all 13 screens (`slimming\`) and the screen code. Its report, condensed:

## Proposed navigation
- **Sidebar, 5 items:** Ask, Notes, Labs, Protocols, Library. Settings becomes a gear row at the foot of the sidebar.
- **Phone tabs:** the same five; More goes away. On a phone, Settings is the last row of Library.
- **Today:** merged into Ask, which becomes the home page, with "Waiting for you" rows above the question box. The ask bar duplicated Ask, and the library counts duplicated the sidebar.
- **Research, Sources, Memory, Books:** moved into Library as "Searches", "Where research comes from", "Your corrections", and "Books and saved pages".

## Must stay reachable
- Searches waiting for her OK, and past searches (the record of exactly which words left the computer). Shown as a home row and a Library count.
- The exact words and destinations on every approval.
- Edit and Forget in Memory: the only way to undo a correction.
- Block and Use for each source, the unlisted-sites switch, and "Update the articles".
- Keep in library, Discard draft and Fresh research on protocols.
- Sign out, and the practice or locked mode note.
- Accuracy flags: `[unclear]`, "not in the report", claims to check, and the safety note.

## Inside screens
- Ask: the example chips repeat the subtitle; show them only when nothing is waiting.
- Notes: "Check the scanner" appears twice; drop "All" from the switcher.
- Labs: identical "Lab panel" rows; put ones to check first, and title rows by their "What's going on" line.
- Protocol article: a full "Source:" line under every point; Fresh research and Teach a correction could go behind a "…" menu.
- Research: raw source codes; group waiting searches by purpose.
- Sources: about 70 rows; collapse each category to one row, with blocked ones first.
- Books: 347 research pages each say "Ready"; show shelves with counts, and only failures.

## Bugs found
1. **Skip doesn't stick.** It only hides a row until the page reloads; there's no way to dismiss a search, so the queue never shrinks.
2. **Orphaned protocol builds.** If she sends a new protocol's or a refresh's searches and then closes the sheet, nothing can write the result.
