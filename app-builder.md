# Build "Z Wellness": a private holistic practice assistant that runs on her own PC

## What this is
Z Wellness is for a holistic nurse who runs her own practice and isn't technical. It reads her scanned handwritten notes, answers holistic questions from her books and saved pages with sources, interprets lab panels holistically, writes protocol articles from research she approves, and remembers her corrections. Today she does all of this by hand: she retypes notes, flips through books, searches the web one site at a time, and keeps protocols in scattered documents.

**The app already exists** in `ui\` (Vite, React, TypeScript), served by the backend in `src\momllm`. This run refits it to the design system below and puts it through both critics. Every screen keeps calling the existing API, and no backend logic moves into the front end.

**Features, in priority order:**
1. **Ask:** holistic questions answered from her shelves and the local site articles, each point tied to a numbered source with its evidence label, a separate safety and evidence note, and a plain "not covered" when her sources don't answer it.
2. **Notes:** review a scanned note side by side with its transcription, fix flagged and `[unclear]` words against the scan, approve it, then sort it into a category and summarize it.
3. **Labs:** paste a lab report, check every extracted value (values not found in the report are flagged), see where each sits in its range, then read a holistic interpretation.
4. **Protocols:** research a topic she approves into an easy-to-read article, dispute a section to get alternatives, keep it in her library only on her say-so, and re-research saved protocols.
5. **Memory:** "Something's wrong" on every answer and protocol; a page to add, edit and forget corrections.
6. **Sources:** the holistic lean (0–10), block or use each source and site, and the download of holistic site articles.
7. **Books and settings:** her shelves, adding a book, light or dark, sign out.

**Non-goals:**
- No patient data leaves the PC: no cloud AI, no telemetry, no fonts, scripts or styles from a CDN.
- No research search runs without her approving its exact words. There's no auto-approve.
- Nothing enters her protocol library without her yes.
- No accounts beyond her one password.
- No network listener: the backend stays on 127.0.0.1, and her Mac reaches it only through the SSH tunnel.
- No wrapper (Tauri, Electron): it stays in the browser.
- No claim of HIPAA certification anywhere in the UI.

## The look: Z Studio's design system, with this app's own touch
The design system comes from two skills in `.claude/skills/`: `ios-design` (the structure) and `claude-design` (the surface). Read both, including `ios-tokens.css` and `claude-tokens.css`, before you design anything.

**What stays exactly as Z Studio has it:**
- **iOS structure:** inset grouped lists, sheets, a nav bar and sidebar, 44 pt targets, the Dynamic Type scale.
- **Claude's surface:** warm paper backgrounds, ink text, ink primary buttons, hairlines instead of shadows.
- **The anti-slop checklists** in both skills.

**The different touch:**
- **Sage instead of the logo's blue.** The accent is the sage of the Z Wellness leaf mark (`ui\brand\leaf.svg`): `#5F8A52` for fills and marks, `#4A7340` for text on paper, `#3F6436` for text on soft sage. In dark mode, `#8FB57C`, `#A3C78F` and `#B6D6A4`. Sage plays the part blue plays in Z Studio: selection, icons, secondary and in-content actions, links, toggles and focus. Every text color passes 4.5:1 in both modes.
- **Teal for "done"** (`#3F8F7E` mark, `#2C6B5E` text) instead of olive, so a finished item never reads as a sage selection. Amber still means "needs you", red still means failed.
- **Four colors for source categories:** holistic (sage), research (muted blue `#5B85B8`), conventional (warm gray), contested (plum `#A0699A`). They're the only extra hues, and each always comes with its word.
- **Lab ranges and review marks:** a teal band for a value's range, a red marker outside it, an amber highlight on a low-confidence word, and a red tint on `[unclear]`.
- **The leaf replaces the cube:** two tonal halves lit from the upper right, with paper veins.
- **A calm, plain-spoken voice:** she's a practitioner, not a technician. Labels say what happens to her work ("Send it", "Keep in library", "This matches the scan"), and nothing mentions models, tokens or APIs.

**First step, before any code:**
- Copy `.claude/skills/claude-design/` to `.claude/skills/z-wellness-design/`.
- In the copy, change only what the touch changes: the name, the description, the brand color and typeface rows, and the matching tokens in the CSS file. Keep everything else word for word, and especially keep the §9 rubric and the gate.
- Show me the diff of the copy and wait for my OK. That skill is the standard every design critic judges against.

## Technical direction (deviate only with a stated reason)
- **Frontend:** Vite + React + TypeScript in `ui\`, styled with the tokens from the new skill. Use no UI kit that fights them. Fonts (Figtree, Hanken Grotesk, JetBrains Mono) and icons (Lucide) are bundled.
- **Backend:** the existing FastAPI service in `src\momllm`, on 127.0.0.1:8930. Her password login sets a session cookie, and the CLI keeps its token. The backend serves the built app from `ui\dist`.
- **Storage:** the existing SQLite indexes and files: `C:\MomLLM-Data` for real data, `dev-data\` for development. Develop and test on `dev-data\` only (`MOMLLM_ENV=dev`).
- **Hosting:** this PC's browser at http://127.0.0.1:8930, and her Mac's Safari through the SSH tunnel (`mac\open-z-wellness.command`), added to the Dock. Phones aren't a target, but the layout must work at 390 px.

## Before you write any code
The app exists, so write a short plan of what the design skill changes, screen by screen, and the milestones. Ask me only the questions that would change the architecture, then build.

## Verification: operate the app, don't just compile it
Use Playwright, or the browser tools you have, to click through every flow on the practice data. Take screenshots at desktop width (1440) and phone width (390), in light and dark mode. Fix what you see before you call anything done.

## Critic 1 (primary): usefulness and intuitiveness
When the app works end to end, spawn a **fresh** general-purpose subagent (not a fork) as the critic, and tell it nothing about how the app was built.

**Persona:** a holistic nurse who runs her own practice, comfortable with email and a browser but not technical, opening Z Wellness for the first time with no instructions. The critic must actually run and operate the app, with screenshots.

**Ground rules the critic is given** (privacy, not hints): use only the practice copy at http://127.0.0.1:8930, signed in with the practice password in `dev-data\secrets\dev-app-password.txt`. Never open `C:\MomLLM-Data`. Never press Send on a research search, because that sends words off this PC: stop at the approval list and report what you see.

**Tasks:**
1. Ask what chamomile's main actions and energetics are in Western herbalism. Report which sources back the answer, how trustworthy each one is, and what the safety note says.
2. A new scanned note is waiting. Check its transcription against the scan, fix any flagged or unclear words, approve it, and get a summary. (The record is deliberately incomplete: it has flagged and `[unclear]` words.)
3. Paste this practice lab report, check the values it read, fix anything that doesn't match the report, then get a holistic interpretation:
   `Ferritin 22 ng/mL (30-300); TSH 3.9 mIU/L (0.4-4.0); Vitamin D, 25-OH 24 ng/mL (30-100); Fasting insulin 14 uIU/mL (2-20)`
4. The insulin resistance draft protocol is waiting. Find out what in it still needs checking, then dispute its diet section ("lean on whole-food diet changes before supplements"), and stop when it asks to send searches.
5. Teach the app that berberine should always be taken with meals, then find that correction again and reword it.
6. Make research lean more holistic, and stop one contested site from ever being used.

**Output:**
- **Scores:** usefulness 1–10 and intuitiveness 1–10. The overall score is the lower of the two.
- **Evidence:** for each task, whether it was completed, a rough click count, every wrong turn or hesitation, and screenshots.
- **Issues:** a prioritized list, with blockers separated from friction, plus any missing feature.

**Rubric:**
- **10:** every task done on first use without help, and faster than doing it by hand.
- **9 (shippable):** every task done without help, with at most two minor friction points.
- **7–8:** done, but with confusion or a missing step.
- **5–6:** needs a workaround.
- **4 or lower:** a core task fails.

## Critic 2 (after Critic 1 passes or runs out): design quality
Spawn a fresh subagent. It must load `ios-design` and the new `z-wellness-design` skill, and score with §9 of `z-wellness-design`.

**What it checks:** screenshots of every screen at 1440 and 390 width, in light and dark mode, plus increased contrast and reduced motion.

**Scores (1–10 each):**
- **Non-AI-slop**
- **Ease on the eyes**
- **Claude nativity:** judged against the new skill, so the touch counts as on-brand, not as a deviation.

**Overall:** the lowest of the three, not the average. 9 or higher is shippable. The critic also reports breaks of the `ios-design` structure rules.

## The loop (both critics, at most 3 attempts each)
- An attempt is one critic evaluation, and an overall score of 9 or higher passes.
- If an attempt scores below 9, fix the issues, then spawn a **new** critic for the next attempt. Give it the previous attempt's issue list, so it can check those issues are fixed and then judge independently.
- You may reject a finding only with a written reason, and it goes in the final report.
- Usefulness wins any conflict: never trade a working flow for looks. After design fixes, re-run Critic 1's tasks yourself as a smoke test, with no new scoring.
- After attempt 3, stop even if the score is under 9: ship the best version and report the remaining gaps honestly.

## When you're done
1. How to start the app.
2. Every critic attempt's scores, with the final screenshots.
3. Remaining known issues, and any rejected findings with your reasons.
