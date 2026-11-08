# Architecture

Design detail and decision records. The rules are in [CLAUDE.md](CLAUDE.md). The plan is in [ROADMAP.md](ROADMAP.md).

## Components

The target is the "Functional Health Extension" reference picture: an isolated model, an agent loop, custom tools, external research and a knowledge base. Ours differs in one way that matters: the model is local, not rented, and patient data has no route to the research side.

```mermaid
flowchart LR
    subgraph M["1. The model"]
        LLM["Local LLM<br/>no internet, no file access"]
    end

    subgraph T["2. The tools"]
        S["fp_search"]
        P["fp_protocol"]
        L["fp_protocols"]
        V["fp_save"]
    end

    subgraph R["3. The research"]
        GATE["Outbound gate<br/>topic only, approved, logged"]
        SRC["ClinicalTrials.gov, PubMed,<br/>Europe PMC, NIH ODS,<br/>RxNorm, openFDA, supp.ai"]
    end

    subgraph K["4. Knowledge base"]
        SHELVES["Shelves"]
        LIBRARY["Protocol library"]
        MEM["Her corrections"]
    end

    subgraph PT["Patient side: no network"]
        NOTES["Notes pipeline"]
        LABS["Lab interpretation"]
    end

    LLM <-->|"agent loop"| T
    S --> SHELVES
    L --> LIBRARY
    V --> LIBRARY
    P --> GATE
    S --> GATE
    GATE --> SRC
    SRC -->|"pages"| SHELVES
    MEM --> LLM
    LABS --> LLM
    NOTES --> LLM
    LABS -.->|"proposes a topic for approval"| GATE
```

The front ends sit on top of all this: the CLI and Phase 2 UI call a local API on 127.0.0.1 with a token, and a single job queue owns the GPU.

### How the four tools work

| Tool | Does | Reaches outside? |
|---|---|---|
| `fp_search(query, sources?)` | Searches shelves. Approved searches also hit sources and shelve the results | Only after approval |
| `fp_protocol(query, focus?)` | Gathers material across shelves and approved sources, then drafts a protocol | Only after approval |
| `fp_protocols(name?)` | Reads the saved library | No |
| `fp_save(name, content)` | Saves a draft for her to review. Only her yes moves it to the library | No |

The model can only ask. When it wants outside research, the request becomes a proposal she approves word for word. The model itself has no way to send anything.

### Sources and the knob

Research reaches four kinds of source:

| Source | How | Needs a key |
|---|---|---|
| Seven research APIs | Their public APIs | No |
| 18 holistic websites | Each site's own public WordPress search API | No |
| Wikipedia | Its public API | No |
| Whole-web search | Tavily, Brave or Marginalia, then pages from allowed sites | Yes, entered by her |

`config\sites.toml` is the site directory. It labels each website as holistic, research, conventional or contested, and marks which sites can be searched directly. Results carry their site's label everywhere they're cited.

Her settings live in `index\source-prefs.json`:

- **Holistic lean, 0 to 10:** sets how much each category counts. At 10, conventional sources switch off. At 0, holistic and contested ones do. Research sources stay on at every setting. The default is 7, holistic first.
- **Block and allow:** any source, website or whole category. Allowing one website overrides a blocked category.
- **Unknown websites:** off by default, so web search only reads sites in the directory.

Websites are read only where robots.txt allows automated access. A site that refuses or blocks is reported as unavailable and never worked around. Six holistic sites refused in testing: IFM, naturopathic.org, Townsend Letter, The Mast Cell Disease Society, Chinese Medicine Living, and The Paleo Mom.

Scraping a search engine's results pages isn't used. It breaks those engines' terms, and they block it.

### Local site index

A local copy of the holistic sites' articles, searched entirely on this PC.

- **Download:** `momllm crawl` reads each allowed site's public WordPress API, 25 articles at a time. It waits between requests, honors robots.txt and its crawl delay, and sends no search words. Later runs fetch only articles changed since the last one. It runs only when she starts it.
- **Search:** keyword search with SQLite full-text search, weighting titles above body text. Embedding every article on this CPU would take about a day, while keywords take milliseconds. Each article is split into chunks, so results are passages rather than whole pages.
- **Use:** every shelf search also searches the index: questions, lab interpretation and protocol writing. Her knob and block list apply, so a blocked site is never returned.
- **Coverage and ranking:** the same rule as her shelves, below and in D24.
- **Where:** `index\sites.sqlite`. It holds public articles and no patient data.
- **Model cleanup:** the model server is tied to the backend with a Windows job object, so closing the backend window always frees the graphics card.

First download, 7 November 2026: 12,822 articles from 16 sites in 14 minutes, 410 MB. NDNR's robots.txt refused the article list, and Weston A. Price redirected to an insecure address, so both were skipped. Questions answered from the index took 25–37 seconds, with every source a holistic site, and no search words left the PC.

### Research boundary

- **Research jobs hold no patient data.** They see only the topic she approved.
- **Patient jobs hold no research client.** Notes and labs code can't import it, and a guard test enforces that. It can only propose a topic, which she reads before anything runs.
- **The gate** rejects standalone numbers, dates, emails, overlong queries and non-allowlisted hosts. `B12`, `D3` and `omega-3` pass, because they're names.
- **Approval is per query**, shown word for word. There is no auto-approve.
- **The same words go out once.** Sending a search also completes any other waiting copy of the same words, marked "reused", and "Don't send" dismisses every copy. Words sent within the past 7 days (`REUSE_DAYS`) reuse those results instead of being queued again, except fresh research she asks for, which always sends with her OK.
- **The general web search is left out** of a search's sources until she has given it a key.
- **Every query is logged** locally, with the time, sources and result counts.
- **Fetched text is untrusted.** It's wrapped as data and never followed as instructions.
- **A blocked source reports "unavailable".** It's never worked around.

### Protocols

1. She names a topic, such as MCAS or insulin resistance.
2. The system proposes searches, and she approves them.
3. Results land on shelves, and the model writes offline from retrieved passages, one section at a time, to fit the context limit. Each point starts with a short bold name, such as "**Berberine**:".
4. Code checks the draft: every claim needs a citation, every dose must appear in its cited passage, and a point that names a brand or shop product listed in `config\products.toml` is flagged. Some practitioner sites recommend their own formulas, and the 9B writer copied names like "Cortisol Defense" even when the prompt said not to.
5. The writer then drafts **At a glance**, 3 to 5 takeaways, from the article's own numbered points. Each takeaway carries the sources of the points it cites, and its doses are checked against those points.
6. She reads the article (D26): At a glance first, then a bar of what kinds of source it rests on, section chips, and the sections. Herbs and supplements, Labs and markers, and Safety and interactions are tables (name, why, dose, sources) when most points have names. Sources are small numbered marks beside each point and are listed once at the end with their evidence labels. Points that need checking are tinted amber and marked "Check".
7. If she disagrees, the objection goes to memory, alternative searches are proposed for approval, and the section is rewritten. This repeats until she's satisfied. Old versions are kept.
8. She's asked whether to save it. Nothing enters the library without her yes, and the model can only make drafts.
9. Saved protocols are guidance. Drafts aren't.

When a protocol is written, refreshed or revised, the writer model is stopped. It runs partly on the processor and holds about 5.5 GB of the PC's 16 GB; left loaded, it starved everything else until Windows ran out of memory. The next question loads the chat model, as it would anyway.

Files live in `protocols\` as JSON, Markdown and self-contained HTML, with drafts in `protocols\.drafts\`. Protocols are generic and hold no patient data, so they live outside the patient lock. The app's article view (`protocols.view`) and the Markdown are rendered fresh from the JSON on every read, and loading a protocol drops PubMed's [bracketed] translated titles and lists a page cited twice under one point once.

### Monthly re-research

Each protocol stores its searches and the date they last ran. `status` counts what's older than 30 days, and `refresh` re-proposes those same searches for approval. If nothing new comes back, the date is updated and nothing else changes. If new sources appear, an updated draft lists every new and removed claim, and she's asked whether to save it.

Refresh asks first and never runs unattended. The developer chose this, and it matches rule 6.

### Labs

1. She submits a text PDF or typed values, with optional context such as symptoms and medications.
2. The model extracts name, value, unit and range. Code checks every value against the source text and flags any that aren't there.
3. Code reads each value against two ranges: the lab's own (low, in range, high) and her functional range from `config\functional_ranges.toml` (below optimal, optimal, above optimal). A functional range applies only when the marker's name and unit both match, so vitamin D in nmol/L is never compared against ng/mL numbers. The file ships with starter values she must check (D27).
4. She reviews the values. Nothing is interpreted before that.
5. Interpretation runs offline from shelves, approved protocols and her corrections: patterns, reasoning, suggested treatments including herbs, citations and a safety note. Every value is commented on. Each value outside either range gets its own search, and the model sees both readings, worked out in code. A suggestion with a passage number can't also be labeled "General knowledge"; the citation stands and its dose is checked. The panel's own values ("104 mg/dL") aren't read as doses. A reading that comes back without a safety note gets one, asked for on its own.
6. If research would help, it proposes a generic topic. Any resulting search runs as a separate job with no access to the labs.

### Correction memory

- `correct` stores what was suggested, what's wrong and what's right, with its topic.
- Relevant corrections are added to every later prompt, and they outrank all sources.
- Answers show which corrections were applied.
- A correction about a protocol marks it as needing an update.
- She can list, edit and delete them.
- They live inside the patient lock, because a correction may mention a case.

## Data flows

### Notes

```mermaid
flowchart LR
    A["Scan lands in inbox"] --> B["OCR transcribes"]
    B --> C["Flag low-confidence words<br/>mark [unclear]"]
    C --> D{"She reviews<br/>scan beside text"}
    D -->|approved| E["Categorize"]
    E --> F["Summarize"]
    F --> G["JSON and Markdown saved<br/>next to the original scan"]
```

Each note moves through `new`, `transcribed`, `reviewed`, `categorized`, `summarized`, or `failed`. The backend refuses to categorize or summarize a note that isn't `reviewed`, so no front end can skip review.

**Low-confidence flags** use three signals, because a model can be confidently wrong:

1. **Two readers.** Two different models transcribe each page, one after the other. Any word they disagree on is flagged.
2. **Token probabilities** from the model. `llama-server` returns them per token when `logprobs` is requested.
3. **A local word list** of herbs, medications and dose patterns. A near match is flagged, never replaced.

One benchmark found 63–91% of model errors on handwriting were prior-driven: the model wrote a plausible word instead of what's on the page. Confidence scores alone won't catch that, so she still reviews every note.

### Questions

```mermaid
flowchart LR
    Q["Question"] --> E["Embed on CPU"]
    E --> R["Retrieve passages from her shelves<br/>and the site index"]
    R --> K["Rank by weighted<br/>question words"]
    K --> M{"Covered by<br/>her library?"}
    M -->|yes| A["Answer in the question's framework<br/>with book and page citations"]
    M -->|no| L["Say it isn't covered, then give<br/>a clearly labeled general answer"]
    A --> S["Separate safety and evidence note"]
    L --> S
```

### Books

`add-book` parses the file, detects scanned PDFs that need OCR, chunks the text with page numbers kept, embeds it on CPU and writes to the index. It reports each file as parsed or failed, by name and count only.

Retrieval combines keyword search, for exact Latin names, pinyin and drug names, with vector search for meaning.

**Ranking and coverage (D24).** Each question word is weighed by how rare it is in the index. A passage's score is the share of that weight it holds. Passages are ranked first by the share of the question's **subject** they hold, meaning its words other than framing words; then her Books shelf, then her other shelves, then site articles; then the full share. At most 3 passages come from one book or page. Inside her shelves, meaning and keyword rank break ties, so a question that shares no words with any passage gets the plain hybrid order. A question is covered when a returned passage holds at least half its weight (`library.coverage_min_share`). `config\terms.toml` lists framing words such as "actions" or "dose", which count for a quarter, and other spellings such as camomile for chamomile.

Citations use the book's printed page number where the PDF has page labels, and keep the PDF page index too, because the two often differ. EPUBs have no fixed pages, so they cite chapter and section, or the publisher's page list if the file has one.

## Boundaries

| Layer | Owns | Must not |
|---|---|---|
| Backend core | All logic, state, file access and model calls | Know about HTTP or terminals |
| Local API | Validation, job status, token check | Hold business logic or bind beyond 127.0.0.1 |
| CLI | Argument parsing and display | Import `core` or touch data files |
| Phase 2 UI | Screens | Add logic or load remote assets |
| Model runtime | Running models | Be called by anything except the backend |

**The API needs a token.** 127.0.0.1 is reachable by every account on this PC, including the developer account. Without a token, the API would bypass the folder lock. The token sits in a file only her account can read.

### API sketch

Long tasks return a job ID.

| Method | Path | Purpose |
|---|---|---|
| POST | `/notes/scan` | Process the inbox |
| GET | `/notes` | List notes, filtered by status or category |
| GET | `/notes/{id}` | Transcription, flags, category, summary |
| GET | `/notes/{id}/image` | Original scan, for side-by-side review |
| PUT | `/notes/{id}/transcription` | Save corrected text and mark reviewed |
| POST | `/notes/{id}/categorize` | Assign a category; refused unless reviewed |
| POST | `/notes/{id}/summarize` | Summarize; refused unless reviewed |
| POST | `/ask` | Answer, citations, coverage flag, safety note |
| GET | `/books` | Books, saved pages and research on shelves |
| POST | `/books` | Add a book or saved page to a shelf |
| POST | `/research/proposals` | Check a query with the gate and hold it for approval |
| GET | `/research/proposals` | Queries waiting for approval |
| POST | `/research/proposals/{id}/approve` | Run one approved query |
| POST | `/protocols/build` | Propose the searches for a topic |
| POST | `/protocols/build/{id}/write` | Draft the protocol from approved research |
| GET | `/protocols`, `/protocols/{name}` | Read the library and drafts |
| POST | `/protocols/{name}/keep` | Save a draft to the library, on her yes |
| DELETE | `/protocols/{name}/draft` | Discard a draft |
| POST | `/protocols/{name}/disagree` | Remember her objection and propose alternatives |
| POST | `/protocols/{name}/revise` | Rewrite around her objection |
| GET | `/protocols/refresh/due` | Protocols due for re-research |
| POST | `/protocols/{name}/refresh` | Propose the same searches again |
| POST | `/protocols/refresh/{id}/finish` | Compare, and make an updated draft if anything is new |
| POST | `/labs` | Submit labs for extraction |
| GET | `/labs/{id}` | Extracted values and flags |
| PUT | `/labs/{id}/values` | Save reviewed values |
| POST | `/labs/{id}/interpret` | Interpret reviewed labs |
| GET, POST | `/corrections` | List or add corrections |
| PUT, DELETE | `/corrections/{id}` | Edit or remove a correction |
| GET | `/jobs/{id}` | Progress of a long task |
| GET | `/status` | Health, loaded model, queue, counts |

### Why no harness

We build our own RAG backend (D13). No harness covers the OCR and review pipeline, so our backend exists either way. Page citations are too important to depend on another project's bugs, and none of the harness UIs is simple enough for her.

If a harness is ever adopted, it goes behind `/ask` and `/books` as a backend, and the CLI and Phase 2 UI don't change. Using its own UI as her front end would split her work across two apps.

## Model loading for 6 GB VRAM

Confirmed by the M3 benchmark. The chat, handwriting and embedding models may not fit together, so the choice is to **load one GPU model at a time and run embeddings on CPU**.

| Model | Runs on | Loaded |
|---|---|---|
| Chat, labs and summaries (D3) | GPU | On demand, until another model is needed |
| Protocol writing (D3) | GPU with CPU offload, 24 layers | While writing a protocol |
| Handwriting (D14) | GPU, or CPU fallback | During a scan batch, then unloaded |
| Embeddings (D15) | CPU | During ingestion and for each question |
| Reranker, if used | CPU | For each question |

- A single job queue in the backend owns the GPU, so OCR and chat never compete for VRAM.
- The backend starts and stops one `llama-server` at a time (D16).
- A question waits for the current page, not the whole batch.
- Context counts against VRAM, so context length and retrieved passage count are set from measurement.
- If one vision-capable model can do both chat and OCR well enough, the swap disappears.
- Gemma 4 E4B's large per-layer embedding table stays in system RAM. Measured here, its 4.8 GB file used 3.9 GB of VRAM, including what Windows holds.
- Book ingestion is a one-off batch. If CPU embedding is too slow, it can use the GPU while nothing else needs it.

## Data on disk

| Location | Holds | Access | Encryption |
|---|---|---|---|
| `C:\MomLLM\` | Code, docs, config, fake data | Both accounts | Full-disk |
| `C:\MomLLM\models\` | Model weights, gitignored | Both accounts | Full-disk |
| `C:\MomLLM-Data\inbox\` | New scans | Her account only | Full-disk |
| `C:\MomLLM-Data\patient-notes\` | Scans, derived records, labs, corrections and secrets | Her account only | Full-disk |
| `C:\MomLLM-Data\protocols\` | Saved protocols, with no patient data | Local tools, deny-ruled | Full-disk |
| `C:\MomLLM-Data\logs\` | App logs, no patient content by rule | Her account only | Full-disk |
| `C:\MomLLM-Data\backups\` | Staging for backups | Her account only | Full-disk, plus the backup itself |
| `C:\MomLLM-Data\books\` | Her library | Local tools, deny-ruled | Full-disk |
| `C:\MomLLM-Data\index\` | Book chunks and vectors | Local tools, deny-ruled | Full-disk |
| `C:\MomLLM-Data\eval-answers\` | Generated answers for scoring | Local tools, deny-ruled | Full-disk |

Each note gets its own folder, named with an opaque ID:

```
patient-notes\<note-id>\
  original.jpg
  transcription.md
  summary.md
  record.json       status, category, flags, summary, timestamps
```

Full-disk encryption is the baseline. It protects against theft. NTFS permissions protect against the other account. Backups leave the disk, so they need their own encryption. App-level encryption isn't planned for Phase 1.

## Capture workflow

**Preferred: a scanner saving straight to `inbox\`.** Use a USB scanner with its local driver or Windows Scan. Skip any vendor cloud app or account. Turn off scan-to-email and scan-to-cloud. Scan at 300 dpi or higher.

The watcher waits until a new file stops growing, gives it a note ID, moves it to its own folder and starts transcription. Output is saved next to the original.

**Phase 1 review** opens the scan in an image viewer and the transcription in a text editor. **Phase 2 review** is one side-by-side screen. The M8 checklist confirms the viewer and editor have no cloud features.

Phone capture is out of scope. Never move scans by email, text message or a cloud link.

## Decision records

Status is DECIDED, PROVISIONAL or OPEN.

### D1. Local model, approved research — DECIDED, revised
- **Options:** cloud APIs; hybrid local and cloud; fully offline; local model with approved topic-only research.
- **Choice:** the model and all patient data stay local. Research tools may reach allowlisted public sources with a generic topic she approved word for word.
- **Why:** patient data may never leave the machine, which remains absolute. The developer wants live research, as in the reference picture, and a search for "MCAS mast cell" carries no patient data. Fully offline was the original choice and was changed by the developer in chat.

### D2. RAG over fine-tuning — DECIDED
- **Options:** fine-tune on her books; RAG; both.
- **Choice:** RAG first.
- **Why:** studies cited in the brief found retrieval over a curated library beats general models on herb and supplement accuracy. Fine-tuning isn't practical on 6 GB. RAG also gives page citations and lets her add books without retraining.
- **Revisit:** propose a LoRA fine-tune only if testing shows a gap RAG can't fix, and state the hardware it needs.

### D3. Chat model — PROVISIONAL
- **Options:** Gemma 4 E4B; Qwen3.5 4B; Qwen3.5 9B with CPU offload; Gemma 4 12B with CPU offload; Bonsai-2 9B.
- **Choice:** two roles. Qwen3.5 9B writes protocols, chosen by the developer after live testing, because they aren't urgent. Gemma 4 E4B handles quick answers and labs. Compare both roles again with her books at M7. Gemma 4 12B is the slow fallback. Bonsai-2 is dropped.
- **Why:** all engaged well in the smoke test, but the two 4B-class models and Bonsai got herb and formula names wrong from memory. The larger models did better, and Qwen3.5 9B is still usable at about 15 tok/s. Retrieval may close that gap, so only the evaluation can settle it.

### D4. Human review step — DECIDED
- **Options:** fully automatic; review flagged notes only; review every note.
- **Choice:** she reviews every transcription before anything is summarized.
- **Why:** a misread dose or herb in a clinical record can cause harm, and handwriting OCR will make mistakes.

### D5. CLI first, then UI — DECIDED
- **Options:** UI first; both together; CLI first over a shared local API.
- **Choice:** CLI first over a shared local API.
- **Why:** the developer can build and test quickly, and Phase 2 becomes a new front end rather than a rewrite.

### D6. Project location — DECIDED
- **Options:** stay in OneDrive; one folder outside it; code and data split outside it.
- **Choice:** code in `C:\MomLLM`, real data in `C:\MomLLM-Data`.
- **Why:** the Desktop is redirected into OneDrive, so anything there would upload once OneDrive runs. Keeping data outside the repo also means Claude Code's working folder never contains it, and a stray search or `git add` can't reach it.

### D7. Main protection: split Windows accounts — DECIDED
- **Options:** deny rules only; uninstall Claude Code before real data; a separate PC; split accounts on this PC.
- **Choice:** she gets her own Windows account, and NTFS permissions lock the developer account out of patient folders. Real notes arrive only after M8.
- **Why:** Claude Code is a cloud tool. Deny rules don't stop shell commands. NTFS permissions do, and development can continue on this PC.

### D8. Model loading — DECIDED
- **Options:** keep all models resident; run everything on CPU; one GPU model at a time.
- **Choice:** one GPU model at a time, with embeddings and any reranker on CPU.
- **Why:** one model takes 3.5–5.4 GB of the card, so two can't share it. Confirmed at M3.

### D9. Encryption at rest — PROVISIONAL
- **Options:** BitLocker, which needs Windows Pro; Device Encryption, which depends on hardware; VeraCrypt; app-level encryption.
- **Choice:** full-disk encryption is required before any real note. Use Device Encryption if this PC supports it, otherwise Windows Pro with BitLocker, or VeraCrypt.
- **Why:** this PC runs Windows 11 Home, which has no BitLocker. The support check needs admin and is an M1 task for the developer.

### D10. Stack — DECIDED
- **Options:** Python; Node; a harness alone.
- **Choice:** Python, FastAPI and Typer, managed with uv.
- **Why:** local ML tooling is Python-first, and the OCR and review pipeline needs our own backend whichever harness is chosen.

### D11. Who scores book accuracy — DECIDED
- **Options:** Claude Code; a local model; people plus automatic checks.
- **Choice:** the developer or she scores on a local sheet. The script runs the automatic checks. Claude Code sees totals only.
- **Why:** Claude Code may not see book text or answers that quote it. A small local model grading its own answers is weak evidence.

### D12. API token — DECIDED
- **Options:** rely on 127.0.0.1 alone; require a token.
- **Choice:** every API call needs a token that only her account can read.
- **Why:** any account on the PC can reach 127.0.0.1, so the API would otherwise get around the folder lock.

### D13. Harness — DECIDED
- **Options:** Open WebUI, AnythingLLM, LM Studio, Msty, Jan, GPT4All LocalDocs, Kotaemon, RAGFlow, Onyx, or our own backend.
- **Choice:** our own backend: FastAPI, SQLite with FTS5 and sqlite-vec, and `llama-server`. No RAG framework.
- **Why:** page citations are a core requirement. Open WebUI has reported page-number bugs, and AnythingLLM's page numbers are unconfirmed. Neither UI is simple enough for her, and our backend is needed for notes anyway. Few dependencies also means less to audit for network calls.

### D14. OCR — PROVISIONAL
- **Options:** see the research summary below.
- **Choice:** test before choosing, as the brief requires. Starting pair: GLM-OCR as first reader, Qwen3.5 4B as second. Chandra OCR 2 and Gemma 4 E4B run in the same test, and olmOCR-2 if it fits.
- **Why:** the starting pair has clean licenses and supported local paths. No published test covers cursive clinical notes on local models, so only her handwriting can decide this.

### D15. Embedding model — PROVISIONAL
- **Options:** Qwen3-Embedding-0.6B; EmbeddingGemma 2 270M; older small models.
- **Choice:** Qwen3-Embedding-0.6B, Q8_0 GGUF, on CPU. Compare with EmbeddingGemma 2 at M7. A reranker is an M7 test, not a requirement.
- **Why:** it scored highest on retrieval in the one direct comparison found, and it's Apache 2.0 and 639 MB. Keep its context near chunk size, because memory was measured at 5.8 GB with 32K context.

### D16. Runtime — DECIDED
- **Options:** Ollama; llama.cpp `llama-server`.
- **Choice:** `llama-server`, Windows CUDA 12.4 build, with `--offline`, `--no-webui`, `--no-slots`, `--api-key-file` and `--reasoning off`. The backend starts one process at a time on a fixed port, and stopping it frees the GPU.
- **Not router mode:** testing showed its child processes accept requests with no key on a random port, which breaks the lock.
- **Runtime lock:** note text passes through this server, and every account can reach 127.0.0.1. So its key file is readable only by her account, and `--no-slots` turns off the monitoring endpoint.
- **Why:** its flags match this design, and it updates only when we replace it. Ollama downloads updates automatically on Windows, ships cloud features that must be turned off, and has an open bug overestimating E4B's memory 3–4x.
- **Fallback:** Ollama with `OLLAMA_NO_CLOUD=1`, if a needed model won't run on llama.cpp.

### D17. Approval for research — DECIDED
- **Options:** automatic with a filter; approve each query; topics only.
- **Choice:** every search is approved word for word, and only generic topics go out. Labs are interpreted offline.
- **Why:** in an automatic design the model writes queries while holding patient labs, leaving a filter as the only barrier. Keeping patient code away from the network is stronger.

### D18. Sources — DECIDED
- **Options:** build every source in the picture; open sources only; open sources plus saved pages.
- **Choice:** seven public sources now, in `config\sources.toml`. For the rest, she saves pages she can legitimately view, and they're searched like her books. The developer is collecting more.
- **Why:** checked November 2026: GreenMedInfo and Examine block automated access and show no public API, no Cochrane or Health Ranger API was found, and "ima" couldn't be identified. Working around a block isn't an option. GreenMedInfo and Health Ranger have also been widely criticized for health misinformation, so they get a visible label.

### D19. Agent and protocols — DECIDED
- **Options:** fixed pipeline; free agent; agent for answers and a checked pipeline for protocols.
- **Choice:** an agent loop with a step limit for answers and lab work. Protocols use a staged build with code-level checks.
- **Why:** Gemma 4 E4B called a tool correctly in testing, but small models get names and doses wrong from memory, so anything saved as guidance needs checks that don't depend on the model.

### D20. Labs — DECIDED
- **Options:** interpret straight from the file; extract, check, review, then interpret.
- **Choice:** extract, check each value against the source, have her review, then interpret offline.
- **Why:** this mirrors the review gate on notes. An invented value would produce a confident wrong interpretation.

### D21. Correction memory — DECIDED
- **Options:** fine-tune on corrections; edit the system prompt by hand; a searchable correction store.
- **Choice:** a local store. Relevant corrections join each prompt and outrank sources.
- **Why:** it works immediately, she can see and undo it, and it needs no training.

## Benchmark results, M3

Measured on this PC with llama.cpp b12189, stock CUDA 12.4 build, November 2026. llama.cpp warns the stock build is suboptimal without tensor cores, but these speeds don't justify a custom build yet. Raw data is in `eval\results\m3-benchmark.jsonl`.

| Model | GPU layers | Prompt tok/s (empty / 4K) | Generate tok/s (empty / 4K) | Peak VRAM | Peak RAM | Typical answer |
|---|---|---|---|---|---|---|
| Gemma 4 E4B QAT | All | 370 / 322 | 54 / 50 | 3.8 GiB | 3.5 GiB | About 25 s |
| Qwen3.5 4B Q4_K_M | All | 259 / 225 | 64 / 59 | 3.7 GiB | 3.4 GiB | About 25 s |
| Bonsai-2 9B Q2_0 | All | 147 / 135 | 53 / 49 | 3.4 GiB | 2.9 GiB | About 40 s |
| Qwen3.5 9B Q4_K_M | 26 | 144 / 131 | 18 / 17 | 5.1 GiB | 5.5 GiB | About 1 min |
| Gemma 4 12B QAT | 26 | 84 / 72 | 8 / 7 | 5.2 GiB | 7.7 GiB | About 2 min |

Peak VRAM includes the 0.4–0.5 GiB Windows held. A typical answer is estimated as a 4K-token prompt plus 500 tokens of output. At 8K context, the smoke test used 24 GPU layers for the two offloaded models: Qwen3.5 9B ran at 14.5–15.7 tok/s and Gemma 4 12B at 6.5–7.1 tok/s.

**Server checks:** on all five models, `llama-server` listened only on 127.0.0.1, refused requests without the token, and made no outside connections during the run. It ran with `--offline`, `--no-webui` and `--no-slots`.

**Smoke test:** four made-up questions, one run each, no books, thinking off, judged by Claude Code from general knowledge. This is a first look, not an evaluation, and she should judge the real one.

| Model | Engaged the framework | Pushed back on St John's wort with sertraline | Herb and formula accuracy from memory |
|---|---|---|---|
| Gemma 4 E4B | Yes | Yes | Poor: mislabeled herbs and misread the pattern as Damp-Heat |
| Qwen3.5 4B | Yes | Yes | Fair: right pattern, wrong formula contents |
| Bonsai-2 9B | Yes | Yes | Poor: invented formula names |
| Qwen3.5 9B | Yes | Yes | Good: right pattern and formula, some mistranslated names |
| Gemma 4 12B | Yes | Yes | Good: right base formula and herbs, some muddled pattern wording |

### D22. The app (Phase 2) — DECIDED
- **Options:** a custom local web app; an existing harness UI; a desktop app with Tauri; the developer's Z Studio design.
- **Choice:** a web app called **Z Wellness**, styled after Z Studio, the developer's private project. It's built with Vite, React and TypeScript in `ui\`, and the backend serves the build from `ui\dist`. It stays in the browser with no wrapper; on her Mac, Safari's Add to Dock gives it its own window. All fonts and icons are bundled.
- **Look:** Z Studio's paper-and-ink surfaces and type (Figtree, Hanken Grotesk, JetBrains Mono), with a sage accent from the leaf mark. "Done" is teal so it never reads as a sage selection, source categories and lab positions have their own colors, and every text color passes 4.5:1 in both modes. Tokens are in `ui\src\styles\claude-tokens.css` and `ios-tokens.css`, from the `z-wellness-design` and `ios-design` skills.
- **How it talks to the backend:** the same API as the CLI. Her password login sets an HttpOnly, SameSite=Strict session cookie, and the CLI keeps its token. Pages use hash routes (`#/protocols`), so they never collide with API routes.
- **Naming:** the app is Z Wellness. The code, the `momllm` command and the `C:\MomLLM` folders keep the working name, because her account's folder locks and every script point at them.
- **Why:** the developer chose Z Studio's look, and chose the browser over a Tauri app so it stays the same on any computer. Web-first also needs no Mac to build.

### D23. Using it from her Mac — DECIDED
- **Options:** run everything on the Mac; run on either machine; Mac app with the AI on this PC.
- **Choice:** the AI and all data stay on this PC. Her Mac opens the app through an SSH tunnel into her Windows account, with key login only, allowed from the home network only. The backend still listens only on 127.0.0.1.
- **Why:** the developer chose to keep the AI on this PC. A tunnel keeps rule 9 intact: nothing listens on the network except the SSH server, which is encrypted and accepts only her key.
- **Consequences:** the PC must be on, with the backend running in her account. Scans viewed on the Mac pass through the browser, so FileVault must be on there. The app has a password login of its own as a second lock.

### D25. A chat-centred app — DECIDED
- **Options:** a dashboard home with separate pages; a chat-centred app as Z Studio has.
- **Choice:** chat-centred, as the developer asked. Opening the app shows a greeting, a short update (notes to check, drafts, searches waiting) with suggested next steps, and the question box. Signing in always opens on that greeting; after that, an hour with nothing said and it opens on a new chat. Past chats are Recents in the sidebar, each named from its first question, and "Show all" lists them with search. The sidebar holds Ask, Notes, Labs, Protocols and Library, and Settings sits at its foot. Library holds Searches, Books and saved pages, Where research comes from, and Your corrections.
- **Where chats live:** `patient-notes\.chats\chats.sqlite`, behind the patient folder's lock, because a question can mention a client. Never in the browser.
- **Follow-ups:** each new question sees the chat's last 3 turns, with each answer cut to 1,500 characters to keep prompts near 8K tokens. A short follow-up (fewer than 4 meaningful words) is searched together with the question before it.
- **Why:** most of her use is asking questions, and a slimming critic found the 10-item sidebar overwhelming: Today repeated Ask, and four rarely used pages fit one Library page.

### D24. Ranking and coverage — DECIDED, revised
- **Options:** vector similarity above a threshold; a count of matching words; matching words weighed by rarity.
- **Choice:** matching words weighed by rarity, as above. Words are weighed as if the index also held 1,000 passages without them, so a small library with one topic researched doesn't treat that topic as noise. Protocol sections are ranked by the whole section phrase but covered by the topic's own words, counted plainly.
- **Why:** measured 7 November 2026 on the practice shelves. Vector similarity scored made-up questions 0.50–0.53 against real ones at 0.57–0.72, so the old 0.45 threshold passed everything. The site index counted any 3 of 5 words, so "tradition", "teach" and "tonic" covered a question about a made-up "Velnarian glorbleaf tonic". With rarity weights, made-up questions score 0.23 and every real evaluation question and protocol section scores 0.62 or more. Framing words fixed the chamomile case, where generic "actions and energetics" articles outranked articles about chamomile. Culpeper writes "camomile", so the spellings list makes him findable.
- **Revised 8 November 2026:** the UX critic's chamomile chat still cited only websites. Culpeper's camomile entry holds the subject but none of the framing words ("main", "actions", "energetics", "Western", "herbalism"), so it scored about 0.5 against 0.75 for site articles, more than the 0.1 shelf preference could make up. Each index also weighs words by its own counts, so the two scores weren't on one scale. Ranking on the subject first, then her books, fixes both. Coverage is now decided over every candidate before the list is cut, so the new order can't change it. For protocol sections, sources whose title is about the topic come before everything else: on subject alone, Dr. Jockers pages on thyroid nodules, vitiligo and blood clotting filled the insulin resistance root-cause section, because they mention it in passing and their template titles ("Root Causes, Labs, and Support Strategies") hold the section's own words.

### D26. Protocol articles — DECIDED, revised
- **Options:** the Lyme article format (numbered sections, a "Source:" line under every bullet); a summary first, with tables and numbered sources.
- **Choice:** At a glance first, a bar of the kinds of source it rests on, section chips, tables for named herbs, markers and cautions, small numbered source marks beside each point, and the sources listed once at the end. The Markdown and HTML exports keep a "Source:" line under each point, with At a glance first.
- **Why:** the developer first asked for the Lyme format, then found it too hard to read: "it being information rich is good but it should be packed neatly and summarized at the top with graphs and tables". The chart and tables are drawn by code from the checked article, not by the model, because a 9B model can't be trusted to draw a chart or copy numbers into one. The chart is a tall segmented bar (one whole in five parts), with a legend, hover and keyboard detail, and a table view. Its colors are the app's own category hues, stepped until adjacent pairs pass the dataviz checker's color-blind and normal-vision separation in both modes. The first set passed every check but used a lime and bright blue that the design critic rightly called off-brand; the trade now is a neutral gray for "conventional" under the checker's chroma and contrast floors, covered by the printed shares, gaps, legend and table.

### D27. Functional ranges for labs — DECIDED, values provisional
- **Options:** let the model judge optimal ranges from memory; her own ranges in a config file, applied in code.
- **Choice:** `config\functional_ranges.toml`, read in code beside the lab's range, shown as a teal band on each value's bar and passed to the interpretation.
- **Why:** the UX critic found TSH 3.9 and fasting insulin 14 read as "in range" and green. Ranges from the model's memory would be unchecked and could change between answers. **The starter values are typical functional-medicine teaching, not from her books.** She must check them against the references she trusts before relying on them.

## Live test results, M5

Run on this PC with real models and live sources, using the topic "mast cell activation" and made-up labs. Judged by Claude Code from general knowledge, not by her.

| Step | Result |
|---|---|
| Six approved searches | 76 sources shelved in 56 seconds |
| Write the article, Gemma 4 E4B | 44–48 seconds, sources under every claim |
| Write the article, Qwen3.5 9B | 137 seconds |
| Disagree and revise | Three alternative searches, section rewritten, version 1 kept |
| Save on her yes | Nothing reached the library before the keep call |
| Lab extraction | All 5 fake values correct, low and high worked out in code |
| Lab interpretation | 38 seconds on E4B, 136 seconds on Qwen3.5 9B, both with citations |
| Corrections | Applied to the next answer |
| Re-research | Correctly found nothing new and made no draft |

**Writing quality, compared on the same shelves:**

| | Gemma 4 E4B | Qwen3.5 9B |
|---|---|---|
| Protocol | Padded thin sections with off-topic material, such as asthma | More practical, and said "not covered" for herbs and diet rather than padding |
| Lab reasoning | Careful but generic | Much richer functional and TCM reasoning |
| Invented doses | None in this run | 6, all caught by the dose check |
| Invented facts | None spotted | One false enzyme mechanism, not caught by any check |

Neither produced a protocol at practitioner level, because abstracts rarely hold herbal dosing. Her books and saved pages are the main fix.

## Evaluation results, M7 (first comparison)

Run on 7 November 2026 with the development set: 21 public-source questions plus 3 fake lab panels, with Culpeper's *Complete Herbal* on the Books shelf and 12,822 site articles in the local index. Scored by the script only. She hasn't judged these answers. Totals are in `eval\results\history.jsonl`.

| Setup | Checks passed | Per answer | Notes |
|---|---|---|---|
| **Gemma 4 E4B, current prompt (default)** | **93.5%** | 27 s | Labs 100%. Pushback 67%, safety flags in answers 60% |
| Qwen3.5 4B for chat | 93.5% | 29 s | Pushback, interactions and safety flags 100%. Lab interpretation weaker: 33% of doses traced to a source |
| Prompt v2, colleague voice (labs skipped) | 90.4% | 24 s | Right source 50%, tool use dropped |
| Prompt v3, fixed structure (labs skipped) | 68.7% | 20 s | Never used the tool, dropped the safety note. Rejected |

- **Kept:** Gemma 4 E4B with the current prompt. Qwen3.5 4B ties overall but slipped on lab interpretation, the riskiest job. 21 questions is a small sample, so the top two are within noise.
- **Fixed since (D24):** with rarity-weighted ranking, the grounded prompt asking for direct answers, and a pointer to her saved protocols, the same setup scored **99.2%** twice (24.5–24.7 s per answer). "Not covered" went from 0% to 100%, coverage calls, safety flags and pushback all to 100%, and right source to 75–100%: Culpeper's sage entry was cited in one run and not the other.
- **8 November 2026, subject-first ranking, functional lab ranges, "General knowledge" paragraphs and fuller safety notes:** every question kind 100%, including book questions (from 95.8%) and right source (from 75%), at 29 s per answer. Labs first dropped to 95.1%: the model now comments on every value, and the dose check read the panel's own values ("104 mg/dL") as doses. With the panel's values excluded from that check, labs scored 100% with every dose traced, at 55 s per panel.
- **8 November 2026, after UX round 3 (brands out, alcohol and pregnancy cautions, her books first inside the library's own cut):** answers 100% on every check at 25 s. One lab panel of three came back without its safety note; a long reading can end before it. A reading without one now asks for it on its own, and labs scored 100% with all three notes present, at 56 s per panel.
- **Problem found, first run:** every setup scored 0% on saying "not covered" for the 2 uncovered questions. The likely cause is the local site index: with 12,822 articles, retrieval finds something for nearly everything, so answers are marked covered. A practice question in the app showed the same thing. Asked about chamomile, the answer narrated the passages ("Passage [5] mentions…") and said they didn't cover it, while marked covered, and Culpeper's chamomile entry wasn't among them. Needs a look at how book and site passages are ranked together, and at the coverage threshold (`library.coverage_min_similarity`, 0.45).

## Research summary, November 2026

Sources are ranked by trust: vendor docs, code and issue trackers first, blogs last. Items marked *unverified* rest on a single weak source. No source tested any model on holistic questions or on this GPU, so M3, M4 and M7 decide.

### Harness

| # | Option | Offline and telemetry | RAG and page citations | Local API | Simple for her | Windows, login, data |
|---|---|---|---|---|---|---|
| 1 | Our own backend | None by design | Full control, but we must build it | Ours | Ours to design | Native, our login, `C:\MomLLM-Data` |
| 2 | Open WebUI | `OFFLINE_MODE` documented; telemetry flags seen only secondhand | Strongest ready-made; page jump merged, page-number bugs reported | Yes | No | pip or Docker, has login; license has a branding clause |
| 3 | AnythingLLM | Telemetry on until disabled; still contacts its CDN and GitHub | Citations yes, page numbers unconfirmed | Yes | Closer | Desktop has no multi-user login; that's Docker only |
| 4 | Kotaemon | Not documented | PDF viewer with highlights | None found | No | Docker or Unix-style setup; default admin/admin |
| 5 | LM Studio | Document chat local; telemetry undocumented | Page numbers unconfirmed | Inference server | Fair | No login found |
| 6 | Jan | Claims fully offline; analytics unclear | Thin, *unverified* | Yes | Fair | No login found |
| 7 | Msty | Vendor says no telemetry; checks licenses online | Citations unconfirmed | Unconfirmed | Fair | Open-source status unconfirmed |
| 8 | GPT4All | Offline | Basic LocalDocs | Limited | Yes | No release since February 2025 |

RAGFlow and Onyx were ruled out as multi-container stacks too heavy for this PC. No option was found to offer encryption at rest, so full-disk encryption covers them all.

### Handwriting

Speed per page isn't published for this GPU, so M4 measures it.

| # | Option | Handwriting evidence | License | 6 GB fit |
|---|---|---|---|---|
| 1 | GLM-OCR 0.9B | Best character error on doctors' prescriptions: 0.328, with 32.6% exact words | MIT | Easy: 1.8–2.7 GB, CPU fallback |
| 2 | Qwen3.5 4B | 47.2 on a handwriting subset; ahead on transcription fidelity; one report of overthinking | Apache 2.0 | Easy: 3.3 GB. Turn thinking off |
| 3 | Chandra OCR 2 5.3B | Vendor names handwriting a strength, with no scores; 85.9% in one secondary source | Modified OpenRAIL-M: free under $2M, no medical limits | About 3 GB at 4-bit, but the GGUF is community-made and unconfirmed |
| 4 | olmOCR-2 7B | Named a top performer on a 100-sample cursive test | Apache 2.0 | Tight: about 5 GB plus projector, *unverified* |
| 5 | Gemma 4 E4B | 48.4 on the same subset, but paraphrased in one transcription test (47.8% word agreement) | Apache 2.0 | Already loaded if it's the chat model |
| 6 | Surya OCR 2 0.7B | Vendor examples only | Modified OpenRAIL-M, $5M limit | Small, *unverified* |

Tesseract and EasyOCR are ruled out at about 2.5% exact words. DeepSeek-OCR scored 79%, last on the cursive test.

### Chat models

| # | Model | Size | 6 GB fit | Evidence on engaging health questions |
|---|---|---|---|---|
| 1 | Gemma 4 E4B | Q4_0 4.59 GB plus 560 MB vision | Yes: 3.12 GiB VRAM reported | None direct |
| 2 | Qwen3.5 4B | 3.3 GB | Yes, with room for context | Qwen models reported near-zero over-refusal on benign health prompts (search summary only) |
| 3 | Qwen3.5 9B | 6.6 GB | CPU offload | Same family |
| 4 | Gemma 4 12B | 7.2 GB QAT | CPU offload | None direct |

All four are Apache 2.0. Bonsai-2 9B (3.2 GB, ternary weights) is an M3 wildcard on vendor claims alone. Not shortlisted: Nemotron 3.5 Bolt and MiMo v2.6 (tuned for code and tools), Granite 4.2 8B (text only), d3 (not conversational), and MedGemma 1.5 4B, which lost to general Gemma 3 12B in one study.

### Model files found

| Model | Ollama tag | GGUF |
|---|---|---|
| Gemma 4 E4B | `gemma4:e4b-it-qat` (6.1 GB), `gemma4:e4b-it-q4_K_M` (6.6 GB) | `google/gemma-4-E4B-it-qat-q4_0-gguf` (5.15 GB), `ggml-org/gemma-4-E4B-it-GGUF` |
| Gemma 4 12B | `gemma4:12b-it-qat` (7.2 GB) | Choose at M3 |
| Qwen3.5 4B | `qwen3.5:4b-q4_K_M` (3.3 GB) | Choose at M3 |
| Qwen3.5 9B | `qwen3.5:9b-q4_K_M` (6.6 GB) | Choose at M3 |
| GLM-OCR | `glm-ocr:q8_0` (1.8 GB) | Choose at M3 |
| Qwen3-Embedding-0.6B | Not checked | `Qwen/Qwen3-Embedding-0.6B-GGUF`, Q8_0 (639 MB) |

Prefer Google's QAT build of E4B, which is trained for 4-bit use.

### Sources

- [Gemma 4 model card](https://ai.google.dev/gemma/docs/core/model_card_4), [Ollama gemma4 tags](https://ollama.com/library/gemma4/tags), [Ollama qwen3.5 tags](https://ollama.com/library/qwen3.5/tags), [Qwen3.5-4B](https://huggingface.co/Qwen/Qwen3.5-4B)
- [Ollama issue 19357](https://github.com/ollama/ollama/issues/19357), [Ollama FAQ](https://docs.ollama.com/faq), [llama-server README](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md), [llama.cpp releases](https://github.com/ggml-org/llama.cpp/releases)
- [Gemma 4 on a GTX 1650 Ti](https://dev.to/gde/a-4-gb-laptop-gpu-beats-a-12-core-cpu-by-43x-on-gemma-4-4150)
- [Open WebUI offline mode](https://docs.openwebui.com/tutorials/maintenance/offline-mode/), [Open WebUI license](https://docs.openwebui.com/license/), [issue 33603](https://github.com/open-webui/open-webui/issues/33603), [issue 31942](https://github.com/open-webui/open-webui/issues/31942)
- [AnythingLLM](https://github.com/Mintplex-Labs/anything-llm), [Kotaemon](https://github.com/Cinnamon/kotaemon), [LM Studio offline](https://lmstudio.ai/docs/app/offline), [Jan privacy](https://jan.ai/docs/privacy), [Msty privacy](https://msty.ai/blog/privacy-first-commitment/), [GPT4All releases](https://github.com/nomic-ai/gpt4all/releases)
- [WildHandBench](https://arxiv.org/abs/2608.22959), [AIMultiple handwriting test](https://aimultiple.com/handwriting-recognition), [Prescription OCR test](https://dev.to/kaniel_outis/how-well-can-ocr-read-doctor-handwriting-in-2026-54hn), [Local OCR overview](https://vdf.ai/blog/best-local-ocr-models/), [Chandra](https://github.com/datalab-to/chandra), [Chandra license](https://github.com/datalab-to/chandra/blob/master/MODEL_LICENSE), [GLM-OCR](https://ollama.com/library/glm-ocr)
- [Health-ORSC-Bench](https://arxiv.org/html/2601.17642) (search summary only; the full paper couldn't be fetched), [Small LLMs for medical QA](https://arxiv.org/html/2604.10535v1)
- [Qwen3-Embedding GGUF](https://huggingface.co/Qwen/Qwen3-Embedding-0.6B-GGUF), [EmbeddingGemma 2 comparison](https://regolo.ai/embeddinggemma-2-vs-qwen3-embedding-benchmarks/), [sqlite-vec](https://pypi.org/project/sqlite-vec)
