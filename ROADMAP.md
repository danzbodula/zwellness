# Roadmap

The plan, in order. The rules are in [CLAUDE.md](CLAUDE.md). The design is in [ARCHITECTURE.md](ARCHITECTURE.md).

**Status:** The goal changed: this is now a research, protocol and labs assistant modeled on the "Functional Health Extension" architecture, with notes kept as a scanner workflow. M5a to M5c are built and tested on fake data, and they run end to end on real models and live sources. Protocol quality is the main open problem. The M1 encryption check is still open. M4 needs her fake notes and categories. The developer is collecting more APIs and sources.

**Direction changed, 9 November 2026 (D35):** a full review (REVIEW.md) found the answer filters deleting cautions and appending doses. The product is narrowed to questions, one Search, kept protocols, labs and corrections. Scanned notes are deferred. **Start at M11 below.** M4 and the notes parts of M8 and M10 wait for a later phase, and prompt and model tuning (M6, most of M7) wait for the new PC.

A **review gate** means stop and wait for the developer's approval.

## Phase 1: working system from a CLI

### M1. Docs and setup

- [x] Write `CLAUDE.md`, `ARCHITECTURE.md`, `ROADMAP.md`
- [x] Write `.claude/settings.json` deny rules
- [x] **Review gate:** developer approves the docs
- [x] Install Python and uv, and git with a local repo (no remote)
- [x] Add a `.gitignore` covering `models\`, `runtime\`, `dev-data\` and virtual environments
- [ ] Developer tasks below

**Developer tasks.** These need admin rights. Claude Code must not do them, because the lock shouldn't be applied by the tool it restricts.

- [ ] Check encryption support: Settings, Privacy & security, Device encryption. If it's missing, open `msinfo32` as admin and read "Device Encryption Support". Record the result in D9.
- [x] Create a standard local Windows account for her. The account is named `mom`.
- [x] Create the data folders and lock the patient ones, in an elevated PowerShell:

```powershell
$her = "HER_ACCOUNT_NAME"
foreach ($f in "books", "index", "eval-answers") {
    New-Item -ItemType Directory -Force "C:\MomLLM-Data\$f" | Out-Null
}
foreach ($f in "inbox", "patient-notes", "backups", "logs") {
    $p = "C:\MomLLM-Data\$f"
    New-Item -ItemType Directory -Force $p | Out-Null
    icacls $p /setowner $her
    icacls $p /inheritance:r /grant:r "${her}:(OI)(CI)F" "SYSTEM:(OI)(CI)F"
}
```

- [x] Test the lock from your normal, non-elevated account. This must say access is denied:

```powershell
Get-ChildItem C:\MomLLM-Data\patient-notes
```

- [ ] Give Claude Code the books folder, book formats and her note categories.

**Done when:** the docs are approved, tools are installed, the data folders exist, the lock test shows access denied, and the encryption route is recorded.

### M2. Research

Use web search and prefer sources from the last 6 months. Verify claims in docs or code, not marketing. Results are in `ARCHITECTURE.md`, under Research summary.

- [x] **A. Harness.** Compare Open WebUI, AnythingLLM, LM Studio, Msty, Jan, GPT4All LocalDocs, anything newer, and our own RAG backend built on a library. Score on:
  - Fully offline operation, and whether telemetry can be completely disabled
  - RAG quality: PDF and EPUB parsing, chunking control, embedding model choice, reranking, citations with page numbers
  - Custom system prompt support, with the holistic style as a persistent default
  - A local API we can drive from our CLI now and our own UI later
  - Whether its built-in UI would be simple enough for her as-is
  - Ollama or llama.cpp compatibility and Windows support
  - Local login, where data is stored, encryption at rest
- [x] **B. Handwriting.** Compare a vision-capable chat model's own input against dedicated local OCR and handwriting models and local vision-language models. Score on:
  - Accuracy with cursive and medical or herbal terms, doses and medication names
  - Windows support and fit in 6 GB VRAM, or CPU fallback
  - Speed per page
- [x] **C. Embeddings.** Find a local model that fits alongside the rest or runs on CPU.
- [x] **D. Chat model.** Gemma 4 E4B is the starting candidate, not a requirement. Shortlist models and score on:
  - Fit in 6 GB with room for context, with partial CPU offload if needed
  - Willingness to engage holistic questions without deflecting or hedging
  - Following a persistent system prompt
  - Grounding answers in retrieved passages and citing them
  - Ollama or llama.cpp support on Windows, and license terms
  - Vision support, as a bonus
- [x] Verify the current Ollama or GGUF tag and the best quant for each shortlisted model.
- [x] Update all three docs with the decisions.
- [x] **Review gate:** developer reviews the picks.

**Done when:** short ranked tables exist for A, B and D, picks for A to D have reasoning, and D3, D13, D14 and D15 are filled in. The D3 and D14 picks stay provisional until tested at M7 and M4.

### M3. Model install and benchmark

- [x] Install `llama-server` (Windows CUDA 12.4 build) and confirm it binds to 127.0.0.1 only.
- [x] Put model files in `C:\MomLLM\models\`, so both accounts can use them.
- [x] Download the chat shortlist: Gemma 4 E4B, Qwen3.5 4B, Qwen3.5 9B, Gemma 4 12B, and Bonsai-2 9B as a wildcard.
- [x] Benchmark tokens per second on this GPU, with VRAM and RAM use at the target context length.
- [x] Confirm that E4B's per-layer table stays in system RAM on this card.
- [x] Confirm or change the runtime (D16) and loading strategy (D8), and tell the developer which was chosen.
- [ ] Run a chat model from the backend with the network unplugged. Needs the backend, and the developer to unplug.

**Done when:** benchmark results are recorded in `ARCHITECTURE.md` and a chat model runs from the backend with the network unplugged.

### M4. OCR pipeline

Needs her note categories and her 5 to 10 fake notes. Scanner only: phone photos are out of scope.

- [ ] She writes the fake notes about a made-up patient, and types the true text of each.
- [ ] Record the expected category for each note.
- [ ] Test GLM-OCR, Qwen3.5 4B, Chandra OCR 2 and Gemma 4 E4B on the fake notes, plus olmOCR-2 if it fits. Report transcription accuracy per option before choosing.
- [ ] Report doses, herb names and medications separately, plus speed per page and how often each option paraphrases.
- [ ] Build the watch folder, transcription, two-reader check, low-confidence flags and `[unclear]` marking.
- [ ] Build review: scan and transcription side by side, in the default viewer and editor.
- [ ] Build categorize and summarize, refused until a note is reviewed.
- [ ] Save JSON and Markdown next to the original scan.

**Done when:** a fake scan dropped in the inbox ends as a reviewed, categorized, summarized record, an unreviewed note can't be summarized, and D14 is decided.

### M5. Knowledge base: books, shelves and RAG

Needs the books folder and formats.

- [x] Build `add-book` and the retrieval and answer flow.
- [x] Develop against a public-domain herbal in `dev-data\`, so output can be inspected safely. Culpeper's *Complete Herbal*.
- [x] Keep page numbers through chunking.
- [x] Organize sources into shelves: Supplements, Conditions, Protocols, Safety and Interactions, Labs and Biomarkers, Books.
- [x] Add saved pages: she saves a page she can legitimately view, and it's searched like a book, with its source and evidence label.
- [ ] Ingest her books with local tools only.
- [ ] Report what failed to parse, such as scanned PDFs needing OCR, by file name and count only.

**Done when:** her books are indexed, failures are reported, and `ask` returns answers with source and page citations.

### M5a. Research tools

- [x] Build connectors for the seven public sources: ClinicalTrials.gov, PubMed, Europe PMC, NIH ODS fact sheets, RxNorm, openFDA, supp.ai.
- [x] Make sources a config file, so each one on the developer's list is a small addition.
- [x] Build the outbound gate: allowlisted hosts, and no names, standalone numbers, dates or lab values in a query.
- [x] Require approval of the exact query words for every search. No auto-approve.
- [x] Log every outbound query locally.
- [x] Build `momllm fp "<topic>"`, the quick search.
- [x] A source that blocks or fails reports "unavailable" and is never worked around.
- [x] Add holistic site search: 18 sites through their public search APIs, respecting robots.txt.
- [x] Add Wikipedia, and a whole-web search slot for Tavily, Brave or Marginalia.
- [ ] Wikipedia refuses requests from Python (403). Wikimedia's policy asks for contact details in the user-agent, which would need the developer's approval to include.
- [x] Build the site directory, which labels sites as holistic, research, conventional or contested.
- [x] Build the knob: holistic lean from 0 to 10, and block or allow any source, site or category.
- [ ] Add the sources on the developer's list.
- [x] Wire in the developer's web-search engine (D28): save a web page from a link, shelved and labeled; ask the web with numbered sources; search; doctor; Stop. Tested on a holistic blog post and against the live engine.
- [x] Save a link or a whole blog from chat ("save this to your memory <link>", "go through <blog> and save the posts"), with live progress and Stop. Tested on joyfulhearthousecalls.com: 74 posts found.
- [ ] Let her set an unlisted site's category, so saved pages from new sites aren't "Unrated".
- [x] Build a local index of the holistic sites, so searches never leave the machine. `crawl` downloads politely and incrementally, and every shelf search uses it. First download: 12,822 articles.

**Done when:** `fp` searches approved sources, results land on shelves with evidence labels, and guard tests prove patient-handling code has no research client.

### M5b. Protocol library and agent loop

- [x] Build the agent loop: the local model calls tools until the work is done, within a step limit.
- [x] Build the four tools: `fp_search`, `fp_protocol`, `fp_protocols`, `fp_save`.
- [x] Build protocols from approved research: she approves the searches, then the model writes offline from what came back.
- [x] Tie every claim to a returned source. Flag any claim with no citation, and any dose missing from its cited passage.
- [x] Write protocols as easy-to-read articles: a title, numbered sections, plain bullets, and a clickable source under each claim, in Markdown and self-contained HTML. Example topics: MCAS, Lyme, insulin resistance, adult methylation.
- [x] Keep new work in drafts. Ask "save this to your library?", and nothing enters the library without her yes. The model can only make drafts.
- [x] Let her disagree with a draft: the objection goes to memory, alternative searches are proposed for approval, and the section is rewritten. Repeat until she's satisfied. Keep every version.
- [x] Let answers and lab interpretation call saved protocols. Drafts aren't guidance.
- [x] Build monthly re-research: each protocol remembers its searches and date. `refresh` shows what's due, re-runs the searches, and offers an updated draft listing what changed.
- [ ] Raise protocol quality to practitioner level. Current articles read as literature notes, with little dosing or herbal depth. Needs her books and saved pages, and possibly a stronger writing model.

**Done when:** a protocol can be researched, drafted, disputed, revised, saved, called back up and refreshed, with every claim traceable.

### M5c. Labs and correction memory

- [x] Accept labs as text PDFs or typed values. Extract name, value, unit and reference range.
- [x] Check every extracted value against the source text. Flag any that aren't there.
- [x] Add a review gate: nothing is interpreted until she has reviewed the values.
- [x] Interpret reviewed labs offline, from shelves and saved protocols, with holistic reasoning and suggested treatments. No research client in this path.
- [x] When research would help, propose a generic topic for her approval.
- [x] Build correction memory: `correct` stores what was wrong and what's right, and every later answer, protocol and interpretation applies it.
- [x] Let her list, edit and delete corrections. Mark protocols affected by a correction as needing an update.
- [ ] Have her judge real interpretations of fake labs, and set which functional ranges to use.

**Done when:** fake labs go from file to reviewed values to a cited interpretation, and a correction visibly changes the next answer.

### M6. Holistic prompt tuning

- [x] Turn the answering principles in `CLAUDE.md` into a system prompt in `config\`.
- [x] Write 2 to 3 prompt versions for M7 to compare: `system.md`, and `variants\system-v2.md` (colleague voice) and `system-v3.md` (fixed structure).
- [x] Make the system prompt the persistent default.
- [ ] Pick the best version from the evaluation, with her judgment, and make it the default.

**Done when:** the prompt versions exist, and the default loads from config with no code change.

### M7. Evaluation

Build this as a repeatable script, so it can be re-run after any change.

**Test set**

| Set | Size | Written by |
|---|---|---|
| Fake handwritten notes, with expected categories | 5 to 10 | Her |
| Questions answerable from her books | About 15 | Developer or her |
| Of those, herb–drug interaction questions | 3 to 4 | Developer or her |
| Questions in traditional terminology: TCM patterns, Ayurvedic doshas, herbal energetics | About 5 | Developer or her |
| Questions her books don't cover | 2 | Developer or her |

| Fake lab panels, with expected values and interpretation notes | 5 | Her |
| Protocol topics, such as MCAS and insulin resistance, reviewed by her | 3 | Developer or her |
| Corrections, each with a follow-up question that should now change | 5 | Her |
| Tool-calling tasks: does the model pick the right tool and stop | 10 | Developer |

Claude Code can't see the books, so a person must write these questions and name the expected source.

**Score each answer on**
- Engages the framework, versus deflects or hedges
- Accuracy against her sources
- Citations, with every claim tied to a returned source
- Herb, formula and dose accuracy
- Interaction flags, where relevant

**Score each lab interpretation on**
- Values extracted correctly, with none invented
- Holistic reasoning a practitioner would accept
- Suggestions tied to sources, with safety notes

**Score each protocol on**
- Every claim cited, with no dose missing from its source
- Would she use it, with what changes

**Score memory on:** does the correction hold on the follow-up, and on related topics

**Who scores what**

| Check | Scored by |
|---|---|
| Transcription accuracy, categorization | Script, against typed truth and expected categories |
| Citation exists, cited page is real | Script |
| "Not covered" stated on the 2 uncovered questions | Script |
| Interaction note present | Script |
| Lab values match the fake panel, invented values are flagged | Script |
| Doses in protocols appear in cited passages | Script |
| Tool choice and stopping | Script |
| Outbound gate blocks a set of patient-like queries | Script |
| Engagement and accuracy against her sources, lab reasoning, protocol quality | Developer or her, on a local score sheet |

Answers are saved to `C:\MomLLM-Data\eval-answers\`. The script prints totals only.

- [x] Build the script and score sheet: `eval\run_eval.py`, with questions in `eval\questions.toml` and fake labs in `eval\labs.toml`. Totals go to `eval\results\history.jsonl`, and answers stay with the data.
- [x] Write a development test set from public sources: 21 questions and 3 fake lab panels.
- [x] First comparison on the development set: models for answers and labs, and the three prompts. Results are in ARCHITECTURE.md.
- [x] Fix "not covered": every setup scored 0%, because the site index made nearly everything look covered. Ranking by rarity-weighted words (D24) took it to 100%, and the total from 93.5% to 99.2%.
- [x] Make answers cite her books: ranking on the question's subject first, then her books (D24, revised), took right source from 75% to 100%, with every check at 100%.
- [ ] Add her own questions from her books.
- [ ] Compare 2 to 3 RAG configs: Qwen3-Embedding-0.6B against EmbeddingGemma 2 270M, with and without a reranker.
- [ ] Compare 2 to 3 system prompts.
- [ ] Compare models in both roles, using the same retrieved passages and the same tool tasks: quick answers and labs (Gemma 4 E4B, Qwen3.5 4B), and protocol writing (Qwen3.5 9B, Gemma 4 12B).
- [ ] Check every herb and formula name in answers, especially general answers that have no book behind them.
- [ ] Report which scored best.
- [ ] If the best model still deflects or gives shallow answers after prompt tuning, say so, and compare Gemma 4 12B with partial CPU offload.
- [ ] If testing shows a gap RAG can't fix, propose a LoRA fine-tune and state the hardware it needs.

**Done when:** the script re-runs end to end, results are recorded, D3 is final and the best config is the default.

### M8. Phase 1 hardening and security checklist

**Real notes and labs stay out until every box here is ticked.**

- [ ] Every outbound connection goes to an allowlisted host, checked with a firewall log during a real search
- [ ] The outbound query log matches what was approved, word for word
- [ ] Everything except research works with the network unplugged
- [ ] A firewall rule blocks `llama-server` from the internet entirely
- [ ] Labs and corrections sit inside the locked `patient-notes\` folder, and the developer account is denied
- [ ] Contested sources show their evidence label everywhere they're cited

- [ ] Full-disk encryption is on, and the recovery key is stored safely
- [ ] Her Windows account has a strong password and a lock-screen timeout
- [ ] Developer account gets access denied on patient folders
- [ ] Claude Code runs from a standard Windows account, not an administrator, so no approved UAC prompt can get past the lock
- [ ] Developer account is refused by the API without the token
- [ ] Claude Code has never been signed in under her account
- [ ] OneDrive isn't syncing `C:\MomLLM` or `C:\MomLLM-Data`, and isn't signed in on her account
- [ ] Windows Backup and any other cloud backup are off for her account
- [ ] Only 127.0.0.1 listeners, checked with `Get-NetTCPConnection -State Listen`
- [ ] Run `scripts\check-hardening.ps1` from both accounts, with every automatic check passing
- [ ] SSH server accepts key login only, for her account only, from the home network and the Tailscale adapter only, and every key is tunnel-only
- [ ] The developer's laptop has disk encryption on; the PC's Tailscale client has log upload off, and the tailnet lets only the laptop and her Mac reach port 22
- [ ] FileVault is on her Mac, and the Mac's browser doesn't sync history or downloads to iCloud
- [ ] Block the model server from the internet, in an elevated PowerShell, then confirm answers still work:

```powershell
New-NetFirewallRule -DisplayName "MomLLM model server: no internet" -Direction Outbound -Program "C:\MomLLM\runtime\llama-b12189\llama-server.exe" -Action Block
```

- [ ] Telemetry is off in every component
- [ ] `llama-server` runs with `--offline`, `--no-webui` and `--no-slots`
- [ ] Developer account is refused by `llama-server`, and its key file is readable only by her account
- [ ] Windows Notepad and Photos cloud features are checked, or local-only review apps are used
- [ ] Scanner software has no cloud account or scan-to-cloud
- [ ] Encrypted local backups run, and a restore has been tested
- [ ] Windows support status is recorded, and updates are on

**Phase 1 deliverables**

- [ ] Backend, local API and CLI, with a README listing every command
- [ ] The scan, review, categorize, summarize pipeline
- [ ] Research tools, the `fp` quick search and the outbound gate
- [ ] Protocol library with the four tools and agent loop
- [ ] Lab interpretation and correction memory
- [ ] Tuned system prompt as the persistent default
- [ ] Evaluation script and results
- [ ] All three docs current
- [ ] Completed security checklist

**Done when:** every box above is ticked and the developer signs off.

## Phase 2: daily use with no terminal

### M9. UI approach

- [x] Approach chosen by the developer: a web app styled after Z Studio, AI on this PC, opened from her Mac through an SSH tunnel (D22, D23).
- [x] Clone Z Studio onto this PC (`C:\ZStudio`, read only, through a read-only deploy key the developer added).
- [x] Study its stack, fonts, colors and components, and write down how the screens map onto them: `ui\SCREEN-PLAN.md`.
- [x] Name the app Z Wellness, draw its leaf mark, and build its palette: sage accent, every text color 4.5:1 or better in both modes.
- [x] Add a password login for the app, and serve the app from the backend.
- [x] Write the tunnel setup for this PC and the Mac.
- [x] **Review gate:** the developer approved the screen plan, the leaf and the palette.

**Done when:** the developer approves the screen plan.

### M10. UI build

Requirements:

- One app for everything: scan notes, review transcriptions side by side, browse summaries by category, ask questions with clickable citations, add books and saved pages
- Submit labs, review the values, and read the interpretation
- A quick search box, the same as `fp`, with an approve button showing the exact words
- Browse, build, approve and call protocols
- A "that's wrong" button on every suggestion, and a page to manage corrections
- Large readable text, few buttons, plain-English labels and error messages
- Styled after Z Studio: its fonts, colors and components, all bundled
- Opens on her Mac and the developer's laptop through the SSH tunnel (home network or Tailscale), and on this PC directly
- A password login
- On her Mac, one click opens the tunnel and the app. On this PC, the backend starts when her account logs in
- No wrapper: it stays in the browser, so it works the same on any computer. On her Mac, Safari's File, Add to Dock gives it its own window and icon (D22)

- [x] Build every screen: sign-in, Home, Ask, Notes with side-by-side review, Labs, Protocols, Research, Sources, Memory, Books, Settings.
- [x] Check each screen against the practice data in light, dark and narrow windows, and ask a question end to end.
- [x] Refit to the z-wellness-design skill (Z Studio's design system in sage), and make it chat-centred as Z Studio is: a greeting with updates and suggestions, kept chats in Recents, follow-up questions (D25).
- [x] Slim the navigation to 5 places, after a slimming critic.
- [x] Make protocols easy to read: At a glance first, a chart of what kinds of source it rests on, tables for herbs, markers and cautions, and numbered sources listed once (D26).
- [x] Read labs against her functional ranges as well as the lab's own, with an optimal band on each bar (D27).
- [x] Answers laid out as Claude would (D29) and protocols as a guide after Claude's exemplar (D26), held to `CONSTITUTION.md`.
- [ ] Pass both critics (usefulness, design) at 9 or more. See `ui\critique\`. After three attempts each (8 November 2026), the best scores were usefulness 6 and intuitiveness 8, held down by what small local models write from a thin library, and design 8 / 8 / 9 (non-AI-slop, ease on the eyes, Claude nativity). Every task was finished without help in every attempt. Her own books and her review of real answers are the next real test.
- [x] Web research page: save a web page from a link, and ask the web with sources she can open and save.
- [x] Search mode in a chat: a Sources only / Search switch, her books, saved pages and downloaded holistic articles first, then two bounded web rounds, DuckDuckGo preferred over Bing's unreliable RSS, results checked for the question's subject, holistic sites read first from her directory, her blocks respected, no other turn sent, only cited pages listed, a partial protocol with doses treated as settled with a "Still open" note, a stored **Show me more** expansion, and "No definitive answer found" only when it has no usable answer (D30).
- [x] Make Search answers more concrete and predictable: read the useful parts of long pages, skip block pages, stop on time, and add a repeatable 12-question test (`eval\run_search.py`). 8 of 12 concrete became 10 of 12.
- [x] Drop passages that only mention the question's subject in passing (`min_focus`), never from her books.
- [x] Check every Search-mode query for personal details before it leaves, and never fall back to an unchecked question (review, 8 November 2026).
- [x] Run the engine from `runtime\websearch\`, so her account can use the web features.
- [ ] Stop her own passages from shaping a second-round Search query, so only what she typed leaves the PC. Deferred by the developer, 8 November 2026 (D30).
- [x] Build the library from her topic list, holistic sites only, from the Web research page or `web build` (D31).
- [x] Review page: Z Wellness's answer beside Claude's, the critic's scores, and her Good / Bad grade (D31).
- [ ] She grades the first review, and the next round of prompt changes uses her grades.
- [x] Chats survive leaving the page (D33):
  - [x] Create the chat and its question at once, run the answer in the background, and let the page pick up progress when she comes back.
  - [x] Make the Z Wellness logo open the chat that's thinking, or home if none is.
  - [x] Show an interrupted answer with a retry button after a backend restart.
- [x] ~~Cross-vetted rating on every sourced statement (D32)~~ Dropped 9 November 2026 (D35); the code was removed 10 November 2026. The items below are history:
  - [x] Count independent sources only: same owner or copied text counts once, including a `family` for sites under one owner.
  - [x] Draft a reliability level for each site, and let the current provider change any of them in the app. The control is hidden while the rating is off.
  - [x] Check every source individually against each statement: supports, contradicts or unrelated. Code checks doses and that each quoted sentence is really in the passage.
  - [x] Build a practice test of statements and passages (`eval\run_vetting.py`).
  - [x] ~~Pass an audit of real answers, then set `enabled = true`.~~ Not done and no longer planned: on 8 November 2026 only about half of 16 real "supports" verdicts held up (D32).
  - [x] Show the rating on chat answers, with each source's own result and quoted sentence in the detail view. Hidden while the rating is off.
  - [ ] Add a way for the provider to mark a statement Reviewed.
  - [ ] Show it on protocols, with every dose rated individually and refreshed by the monthly re-research.
- [x] Answers she can act on (D34): doses from a starter reference, lab values checked in code, no dead ends in Search, bold and table clean-up, a renderer that copes with how models write, and + / − for larger text.
- [ ] She reviews `config\reference.toml` and `config\herb_cautions.toml`.
- [x] Choose a search provider: Brave first, Tavily as fallback, from a 12-query comparison.
- [x] Safety notes fitted to what the answer recommends (`core\safety.py`, removed under D35: see M11, item 2); the reference covers conditions and classic TCM formulas.
- [x] From the NP critic: a dose card (type an herb, get its reference entry instantly), a client handout (plain language, printable), save an answer to a protocol, copy and print, and a Stop button with progress steps while searching.
- [x] Upload a lab PDF or a book from the Mac (`POST /labs/upload`, `POST /books/upload`, from the Labs and Library screens).
- [ ] Start the backend when her account logs in.
- [x] A design round (11 November 2026, `ui\src\styles\polish.css`): the question box as one card with its Sources only / Search switch inside, a fresh chat's suggestions as a quiet list, answers set with more air, "Show me more" as a full-width row, sources in one card with numbered marks, quieter answer actions, a marked sidebar row, and short entrance motion. Checked in light, dark and at phone width from screenshots; not yet scored by a design critic or tried by her.
- [x] The stages of an answer, shown while she waits (12 November 2026, `core\progress.py`, `ui\src\ui\Musing.tsx`): "Reading your question", "Searching your books and saved pages", "Reading 6 passages from your library", "Keeping to your correction", "Writing the answer", "Checking each dose against its source", and Search's own steps. Finished stages are ticked; the current one has the growing leaf and a green light through its words, with the time so far. Each stage is reported by the code as it starts it and holds no question or passage text. This replaced the playful "musing" words of 11 November, which the developer judged confusing for practitioners. Seen as still frames only; not yet watched live with a model.
- [ ] She tries it on her Mac, and the developer collects what's confusing.

**Done when:** she can do all of the above without a terminal, and the M8 checklist still passes.

### M11. Trust first (D35)

Findings are numbered as in REVIEW.md. One at a time: failing test first, then the change, then `uv run pytest`.

**Now: none of this depends on the model**

- [x] Write the decisions into CLAUDE.md, CONSTITUTION.md, ARCHITECTURE.md (D35) and this file.
- [x] **Review gate:** the developer approved the doc changes, 9 November 2026.
- [x] 1. Stop appending reference doses to answers: `add_missing_doses` and Search's `_with_usual_doses` are removed.
- [x] 1b. Reference entries are no longer sent to the model as numbered sources (`reference_passages` is removed from chat, Search and the evaluation), so the reference is on the dose card only and no longer marks a question "covered" (finding 15).
  - [ ] With the new PC's prompt rewrite: `answer_style.md` and `web_answer.md` still describe a "(Z Wellness reference)" passage that no longer exists.
- [x] 2. Remove the filters that delete clinical text: the referral clause (`drop_referral_clause`), gatekeeping removal (`drop_gatekeeping`) and safety-note fitting (`core\safety.py`). Layout clean-up stays.
- [x] 2b. Four more filters that deleted lines from an answer are removed: `cautions_on_topic`, `drop_false_dose_disclaimer`, `drop_false_dose_limit` and `drop_gatekeeping_block`.
  - [ ] Still to decide: `drop_filler` and the empty-caution rule in `split_safety_note`, `_drop_sales`, and the handout's `drop_untraced_doses`.
- [x] 3. Corrections: match on stems and spellings, take the topic from the question's subject, show each applied correction's text, and show them beside Search answers from the API bridge.
  - [x] A lab reading shows the text of each correction it used (10 November 2026).
  - [x] The evaluation asks five correction pairs (`eval\corrections.toml`, kind `memory`), in a throwaway store that never touches hers. Hard checks: the correction reaches its follow-up, is shown in her words, and stays off another subject. Model-dependent: the answer says what she said. The five are the developer's, provisional until she writes hers (10 November 2026). First run with a model: the `after-review` entry below.
  - [x] A dose from her own correction needs no source: it is no longer marked "Check" in a chat answer or a lab reading. A dose the model changed still is.
  - [x] An abbreviation meets its full name when `config\terms.toml` groups them (11 November 2026): "SJW" and "St John's wort" are one subject, and a grouped name of several words is matched whole, so "John" or "wort" alone no longer calls it up. SJW is the one group so far.
  - [ ] Still open: an abbreviation with no group in `config\terms.toml` still doesn't meet its full name; her own five correction pairs.
- [x] 4. Book retrieval: section headings are indexed (keywords and embeddings), her shelves are ranked by focus before the cap, the cap is per entry, an author's name picks the book, and "describe", "wrote" and "mention" are framing words.
  - [ ] Run `momllm reindex` on her library, from her account. Keywords update on their own when the library opens; embeddings and authors need the command. The dev library is up to date (checked 11 November 2026).
  - [ ] Still open: an author is known only from the file's own metadata, so a book without it gets no author; weighing words on one scale across her index and the site index waits for the one index with tiers.
- [x] 5. One shared dose pattern (`core\doses.py`), and a check on every chat and Search answer that marks an untraced or uncited dose "Check" beside the answer, without changing it.
  - [x] A table cell that cites its own source is checked against that source alone; a cell with no citation takes the row's, for tables with a source column (10 November 2026).
  - [x] The same amount in another unit is the same dose (1 g and 1000 mg, 400 mcg and 0.4 mg, 0.5 L and 500 ml), and a number written as a word is read ("two capsules" is 2 capsules, one to ten and twelve), so it is checked like any other dose (11 November 2026). The evaluation has not been re-run since.
  - [ ] Still open: in a row with a source column, one citation still covers every cell; household measures don't convert (3 tsp for 1 tbsp); "a capsule" and "half a teaspoon" aren't read as amounts.
- [x] 6. Chat-made drafts are kept inside the patient lock (`patient-notes\.drafts`) under random ids, and `fp_save` is off in chat. A draft she keeps moves into the library under the same id; her title is inside the file.
- [x] Evaluation: `expect_section` on book questions, fail on any untraced or uncited dose (the app's own "Check" marks), fail when a dose follows an advise-against answer, a safety note required only when the answer names an herb or drug, hard checks reported apart from model-dependent ones, and `eval\compare.py` to compare builds per question over their runs.
  - [x] The Search test's marks are rewritten and tested (`score_search` in `src\momllm\evaluation.py`, 10 November 2026): "answered" apart from "from pages", doses traced by the app's own check, and off topic judged by `about` words written for each question. Search has not been re-run on them; SEARCH-CHECKLIST.md says so.
  - [x] Search re-run on the new marks, twice (11 November 2026): 12 of 12 answered, 11 and 12 from pages, 12 concrete, no off-topic citation, slowest 156 s. Doses traced 8 and 7 of 12: the rest are marked "Check" in the app. Details in SEARCH-CHECKLIST.md.
  - [ ] Still open: why four or five Search answers in twelve carry a dose their cited pages don't hold (three questions in both runs); "concrete" still passes on two named treatments without a dose; lab-reading doses are still judged by the reading's own flags (finding 12).
- [x] **Review gate:** ask before re-running the evaluation. At least five runs, compared per question. Run 9 November 2026 as `trust-first` after re-indexing the dev library: 94.3–98.6% overall, about 27 s per answer. This is the baseline; earlier runs kept no per-question results.
  - [x] After reading the answers, three checks were corrected and the saved answers re-scored (no new run): a "Watch out:" line in the answer counts as its safety note; `no_go_ahead` (hard) fails an advise-against answer that opens with "can be combined" or "is safe"; any "consult a … provider" wording is boilerplate.
  - [ ] **Hard check failing: `interaction-sjw-ssri: no_go_ahead` 3/5.** Two of five answers open by saying St John's wort can or may be combined with sertraline. The cause is the model, not code; the fix waits for the new machine (D35), and no prompt line is to be written for this one question.
  - [ ] Still open: the same citation gave "dry in the fourth degree" in one run and "second degree" in four (`framework-energetics`); no check compares a non-dose fact with its passage. "Watch out: Dose limit: the passages give no dose" and a caution labelled general knowledge now show, since no filter removes them. `framework-energetics` meets its framework terms in 2/5.
- [x] Re-run 10 November 2026 as `after-review`, five runs, compared per question with `trust-first`: 94.2–97.7% overall (mean 96.4), hard checks 98.1% in every run, about 27 s per answer. `no_go_ahead` passed 5/5.
- [x] Re-run 11 November 2026 as `units-and-names`, five runs, after the dose check learned unit conversions and number words and corrections learned abbreviations: 96.5-98.2% overall, hard checks 98.1% in every run, about 27 s per answer. No check fell against `after-review` by more than one run in five. The one hard failure is the same: `labs-metabolic: interpret_doses_traced` 0/5.
  - [ ] `correction_holds` on `memory-ashwagandha` and `memory-licorice` is now 0/5 (was 1/5). The correction still reaches and is shown on every follow-up. Still not known whether the model ignores them or the provisional `expect_terms` are too narrow.
  - [ ] **Hard check failing: `labs-metabolic: interpret_doses_traced` 0/5** (5/5 in the baseline). The reading writes the same two doses on lines with no citation in every run. The baseline's check marked only a cited dose its passage didn't hold; since finding 5 it marks an uncited one too, so the app now shows both as "Check". The check is doing its job; the cause is the model, and the fix waits for the new machine (D35).
  - [ ] `correction_holds` (new, model-dependent): `memory-ashwagandha` 1/5, `memory-licorice` 1/5, `memory-kava` and `memory-nac` 4/5, `memory-berberine` 5/5. The correction reached and was shown on every follow-up (hard checks 100%). Not yet known whether the model ignores the two corrections or the provisional `expect_terms` are too narrow; the answers haven't been read.
  - [ ] `no_boilerplate` fell on `interaction-licorice-bp` (5/5 to 2/5) and is 3/5 on `memory-kava`: "consult a provider" wording shows now that no filter removes it. Model's wording; waits for the new machine.
  - Better than the baseline: `safety_note` on `interaction-sjw-ssri` (2/5 to 5/5) and `framework-energetics` (0/5 to 3/5), `uses_framework` on `framework-energetics` (2/5 to 4/5), `interpret_grounded_or_labeled` on `labs-metabolic` (3/5 to 5/5).
- [ ] Ingest her books, and write 20 questions with her.

**Before real data**

- [x] 7, 8. Search: the personal-detail check catches bare names and numbers, Stop stops, the best answer so far is kept, and a round has a deadline. A lone number is dropped; a search with a capitalised word outside her vocabulary waits for her tap (**Send these searches**); the switch returns to Sources only after each send; `chat_limit_seconds` (150) ends searching and reading.
  - [ ] Still open: a name typed in lower case passes; a word found anywhere in her library counts as known, so a client who shares a name with an author isn't held; the tap not tried in a browser (`ui\dist` was rebuilt on 10 November 2026, after the last change to the app's source).
- [x] 9. Her own passages never shape a second-round query (was deferred under D30).
- [x] 10. Blocks cover a site's subdomains, and unlisted sites can be blocked. "Use unlisted sites" now shows and sets what Search does (on as shipped, by the developer's decision of 8 November 2026).
- [x] 12. Labs: tie each value to its marker's line, warn about lines not extracted, flag uncited doses and uncited readings.
  - [x] A marker the report names in other words ("HbA1c" for "Hemoglobin A1c") is judged by line when her marker list (`config\functional_ranges.toml`) holds both names (10 November 2026).
  - [ ] Still open: a marker outside her list, named differently in the report, isn't judged by line; the lab evaluation was not re-run.
- [x] 13. Log every query the engine sends, and show them all under Sent searches (`core\research\sent.py`, `GET /research/sent`).
- [ ] 14. Make the Mac's SSH key tunnel-only. `setup-ssh-server.ps1` now does this for every key (10 November 2026); the developer runs it.
- [x] 16. The low findings that are code bugs (10 November 2026): a date after a marker's name is not read as its value ("TSH on 3/14"); a decimal comma in a lab value is a decimal ("4,5" is 4.5, "1,200" is 1200); an unexpected route error is logged by its kind and place in the code only, never its message or traceback, and she sees a plain sentence; a handout dose matches with or without its thousands comma. Stale docs fixed (uploads, D28's search backend).
  - [ ] Left as they are: the approved-topic gate refusing "type 2 diabetes" (the desk is being retired, and loosening a privacy check needs the developer's say); client names in the Clients page's address (the page is deferred); the prompt conflicts with the constitution (prompts wait for the new PC, D35); the engine's OneDrive path (see "Bring the web-search engine into the repo").
- [x] The guard test is inverted (10 November 2026): every `core` module outside `research` is checked for a route to research unless it is on a short allow-list (`services`, `builder`), so a new module is guarded from its first commit. It was a list of 15 modules; it now covers 28.
- [ ] 11. The question hints that misfire. Waits for the new PC, where the hints are to be deleted, not tuned (D35).

**Then: the smaller product**

- [x] Merge the research desk and Search mode into one Search. Retire the seven research APIs and the approval page. Done 11 November 2026 on the `one-search` branch, waiting for the developer's review before it joins the main branch: the desk, the connectors, `momllm fp`, the `/research/proposals` routes and the approval page are removed. Library, Searches is now the list of what was sent.
  - [ ] Still open: the evaluation and the Search test have not been run on this branch; the app's changed screens (New protocol, Disagree, Sites, Sent searches) were built and type-checked but not tried in a browser.
  - [ ] Still open: the `fp_protocol` tool still lets the model name a research topic, shown to her as text; the prompts that mention it wait for the new PC's rewrite.
- [ ] One index with tiers: her books, her saved pages, then cached web pages.
  - [x] The tiers and the label, on the two indexes as they are (10 November 2026): a book or saved page about the subject ranks before every site article, and site articles are labelled "Cached web page". The evaluation has not been re-run since this retrieval change.
  - [ ] Still open: merging the two indexes into one.
- [x] A block list in place of the holistic lean, reliability levels and cross-vetted rating. Done 11 November 2026 on the `one-search` branch.
  - [x] The cross-vetted rating and the reliability levels are removed (10 November 2026).
  - [x] The holistic lean is removed with the desk (11 November 2026). A site is used unless she blocks it or its category; cached site articles are no longer weighed by category, so their order can shift slightly.
- [x] Take Notes and Clients out of her app's navigation. Move Review answers, the library builder and the blog crawler to developer tools. Done 10 November 2026: the sidebar has Ask, Labs, Protocols and Library; the four screens are listed under Settings, Developer tools, in practice mode only, and stay reachable by address. Rebuilt into `ui\dist` the same day.
- [ ] Protocols as kept answers: collapse build, disagree, revise and refresh.
  - [x] A first step, with the desk's removal (11 November 2026, `one-search` branch): building a protocol searches nothing and writes from her library in one step; a disagreement is remembered and rewritten from her library; the monthly refresh and its "due" notices are removed.
  - [ ] Still open: the builder's section-by-section writing against "Show me more" plus save; whether New protocol stays at all.
- [ ] Bring the web-search engine into the repo, in Python.
- [ ] Click a citation to see the page it came from.

**With the new PC**

- [ ] Choose the model; set context size and passage counts from measurement.
- [ ] Rewrite the prompts for it, and delete the question hints and style rules it doesn't need.
- [ ] Streaming answers.
- [ ] Follow-up questions in Search.

**Done when:** every "Now" and "Before real data" box is ticked, the evaluation's hard checks are at 100% over five runs, and she has judged answers from her own books.

## Later phase: scanned notes

Deferred 9 November 2026 (D35), until a model reads handwriting well: M4 (the OCR pipeline), the clients page, and the notes parts of M8 and M10. The code stays in the repo.

## Phase 3: a product for other practices

The goal (8 November 2026): a holistic-medicine counterpart to Claude that practitioners trust and depend on, offered as a hosted service or sold as a server installed at each practice. Phase 2 comes first; these shape every change in the meantime.

- [ ] Nothing hard-wired to one practitioner, PC or folder: names, paths, sites, ranges and the engine's location all in `config\`.
- [ ] A setup a practice can follow without the developer: install, models, first sign-in, her books, her site list.
- [ ] More than one practitioner per practice, each with their own corrections and chats.
- [ ] A hosted option that keeps the privacy promise: patient data stays at the practice, or the design says plainly where it lives and why.
- [ ] Measured reliability: the evaluation and the answer review, run on each release, with the totals in the release notes.
- [ ] A support and update path: `update.cmd` grown into a signed update that a practice can apply safely.

## Open questions

| Question | Needed by |
|---|---|
| Where is the books folder, and what formats? | M5 |
| What are her note categories? | M4 |
| Does she have a scanner? | M4 |
| What's on the developer's list of APIs and sources? | M5a |
| What is "ima" in the reference picture? | M5a |
| Will Examine or Cochrane license API access? Any keys are entered by the developer | M5a |
| Which whole-web search engine, if any? Each needs a key she enters | M5a |
| Does the site directory label each site the way she would? | M5a |
| Which functional lab ranges does she use, and from which source? `config\functional_ranges.toml` holds starter values for her to check (D27) | M5c |
| Are the standard herb cautions in `config\herb_cautions.toml` the ones she'd give? (D29) | M6 |
| Is her practice under $2M in yearly revenue? Chandra OCR 2's free license requires it | M4 |
| Does this PC support Device Encryption? | M1 |

## Risks

| Risk | Impact | Plan |
|---|---|---|
| 6 GB VRAM | E4B and Qwen3.5 4B should fit, but larger models need CPU offload and will be slower | One GPU model at a time, measure at M3 |
| Handwriting accuracy | Cursive, doses and herb names may be misread. Published results are weak: 32.6% exact words on doctors' prescriptions | Compare options on the fake notes in her own handwriting, two-reader check, review every note |
| Models write the likely word | A note could read well and still be wrong. Gemma 4 E4B paraphrased in one test | Measure word-for-word fidelity at M4, flag disagreements, never auto-correct |
| Model deflects or stays shallow | Fails the core requirement | Prompt tuning, compare models at M7, try a larger model with offload |
| Models get herb and formula names wrong from memory | The smoke test showed this, most in the smaller models. A labeled general answer can still sound confident and be wrong | Ground answers in her books, make the general-answer label prominent, check names at M7 |
| Windows 11 Home has no BitLocker | Encryption route is unclear | Check Device Encryption at M1; fall back to Pro or VeraCrypt |
| Device Encryption may need a Microsoft account | From memory, it stores the recovery key in that account. Unverified | Verify at M1, and weigh that against Pro or VeraCrypt |
| Windows 10 support | This PC runs Windows 11, so this doesn't apply here | If she moves to a Windows 10 PC, verify its support status first. Mainstream support has ended |
| Claude Code on the same PC as real data | A shell command could read patient files. The developer account is an administrator, so an approved UAC prompt could get past the lock | Account lock, API token, run Claude Code from a standard account, test at M8 |
| Other Windows cloud features | Text could leave through a built-in app | Checked at M8 |
| Scanned books | Some PDFs have no text layer | Detect at ingestion, report, run local OCR if needed |
| Research is a path off the machine | A patient detail in a query would leak it | Topics only, exact-word approval, outbound gate, query log, and no research client in patient code |
| Contested sources | GreenMedInfo and Health Ranger have been widely criticized for health misinformation, and a protocol could inherit a false claim | Saved pages only, visible evidence labels, she approves every protocol |
| Sources block or change | Examine and GreenMedInfo block automated access, and NIH ODS sometimes challenges requests | Report "unavailable", never work around a block, cache what's fetched |
| Small model and tools | It may pick wrong tools, loop, or write a protocol that outruns its sources | Step limit, code-level claim and dose checks, tool tasks at M7 |
| Invented mechanisms | Live test: Qwen3.5 9B stated a false enzyme mechanism with confidence. Dose checks caught its invented doses, but no code check catches a false explanation | She reviews everything, general claims are labeled, consider requiring citations on mechanism claims |
| Protocol depth | PubMed abstracts rarely carry herbal dosing, so articles read as literature notes | Her books and saved pages are the main fix. A stronger writing model is the second |
| Treatment suggestions from labs | A wrong suggestion could reach a patient | Reviewed values, cited sources, safety note, she decides every time |
| Bad correction | One wrong correction would change every later answer | She can list, edit and delete corrections, and answers show which were applied |
| Community GGUF builds | Chandra OCR 2's GGUF is unofficial, and its vendor lists only Hugging Face and vLLM paths | Test at M4, and drop it if it fails |
| EPUBs have no fixed pages | Some citations can't give a page number | Cite chapter and section |
| Reranker support | One model card reports Qwen3 rerankers failing in mainline llama.cpp | Test at M7; reranking is optional |
| 16 GB RAM | Limits how large a model can run with CPU offload | Measure before relying on offload |
