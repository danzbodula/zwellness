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
| `fp_save(name, content)` | Saves a draft for her to review. Only her yes moves it to the library. Not offered in chat or lab readings (D35): a chat's draft is made by her button, inside the patient lock, under a random id | No |

The model can only ask. When it wants outside research, the topic is recorded and shown to her; she looks it up herself with Search. The model itself has no way to send anything, and nothing it writes is sent for it.

### Search and the site directory

Since 11 November 2026 there is one way to the web: Search, on the web-search engine (`core\research\websearch.py`, D28 and D35). The approve-each-query desk, its seven research APIs, the Wikipedia and whole-web connectors and the approval page are removed. `core\research\http.py` only downloads articles for the local site index; it can't send a search.

`config\sites.toml` is the site directory. It labels each website as holistic, research, conventional or contested, and marks which sites can be downloaded. Results carry their site's label everywhere they're cited.

Her settings live in `index\source-prefs.json`, and they are a block list:

- **Block and allow:** any website or whole category. Allowing one website overrides a blocked category. A listed site is used unless she blocks it. There is no holistic lean: a settings file saved with one still opens, and the lean is ignored.
- **Unlisted websites:** Search reads them after every listed site, marked "Unrated website", unless she turns "Use unlisted sites" off.
- **Order:** Search reads holistic sites first, then research, then conventional.

Websites are read only where robots.txt allows automated access. A site that refuses or blocks is reported as unavailable and never worked around. Six holistic sites refused in testing: IFM, naturopathic.org, Townsend Letter, The Mast Cell Disease Society, Chinese Medicine Living, and The Paleo Mom.

Scraping a search engine's results pages isn't used. It breaks those engines' terms, and they block it.

### Local site index

A local copy of the holistic sites' articles, searched entirely on this PC.

- **Download:** `momllm crawl` reads each allowed site's public WordPress API, 25 articles at a time. It waits between requests, honors robots.txt and its crawl delay, and sends no search words. Later runs fetch only articles changed since the last one. It runs only when she starts it.
- **Search:** keyword search with SQLite full-text search, weighting titles above body text. Embedding every article on this CPU would take about a day, while keywords take milliseconds. Each article is split into chunks, so results are passages rather than whole pages.
- **Use:** every shelf search also searches the index: questions, lab interpretation and protocol writing. Her block list applies, so a blocked site is never returned.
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
5. The writer then drafts the **Summary**, 4 or 5 labelled lines, from the article's own numbered points. Each takeaway carries the sources of the points it cites, and its doses are checked against those points.
6. She reads the article (D26): the Summary first, then a bar of what kinds of source it rests on, section chips, and the sections. Herbs and supplements, Labs and markers, and Safety and interactions are tables (name, why, dose, sources) when most points have names. Sources are small numbered marks beside each point and are listed once at the end with their evidence labels. Points that need checking are tinted amber and marked "Check".
7. If she disagrees, the objection goes to memory, alternative searches are proposed for approval, and the section is rewritten. This repeats until she's satisfied. Old versions are kept.
8. She's asked whether to save it. Nothing enters the library without her yes, and the model can only make drafts.
9. Saved protocols are guidance. Drafts aren't.

When a protocol is written, refreshed or revised, the writer model is stopped. It runs partly on the processor and holds about 5.5 GB of the PC's 16 GB; left loaded, it starved everything else until Windows ran out of memory. The next question loads the chat model, as it would anyway.

Files live in `protocols\` as JSON, Markdown and self-contained HTML, with drafts in `protocols\.drafts\`. Protocols are generic and hold no patient data, so they live outside the patient lock. The app's article view (`protocols.view`) and the Markdown are rendered fresh from the JSON on every read, and loading a protocol drops PubMed's [bracketed] translated titles and lists a page cited twice under one point once.

### No re-research

Removed 11 November 2026 (D35). A protocol is written from her library and searches nothing, so there is nothing to re-send each month. `protocol` writes a draft from her shelves, `disagree` records her objection as a correction, and `revise` rewrites the disputed section from her shelves with the objection in front of the writer. A protocol written earlier keeps the list of searches it was built from.

### Labs

1. She submits a text PDF or typed values, with optional context such as symptoms and medications.
2. The model extracts name, value, unit and range. Code checks every value against the source text and flags any that aren't there, or that sit beside a different marker (two values swapped between markers are both "in the report"). Lines of the report that hold a number no value was read from are listed for her.
3. Code reads each value against two ranges: the lab's own (low, in range, high) and her functional range from `config\functional_ranges.toml` (below optimal, optimal, above optimal). A functional range applies only when the marker's name and unit both match, so vitamin D in nmol/L is never compared against ng/mL numbers. The file ships with starter values she must check (D27).
4. She reviews the values. Nothing is interpreted before that.
5. Interpretation runs offline from shelves, approved protocols and her corrections: patterns, reasoning, suggested treatments including herbs, citations and a safety note. Every value is commented on. Each value outside either range gets its own search, and the model sees both readings, worked out in code. A suggestion with a passage number can't also be labeled "General knowledge"; the citation stands and its dose is checked. The panel's own values ("104 mg/dL") aren't read as doses. A reading that comes back without a safety note gets one, asked for on its own. Every dose in a reading is checked with the shared dose check: one with no source cited, including a "General knowledge" one, or one its cited passage doesn't hold, is marked "Check". A reading that found sources and cites none says so in a banner.
6. If research would help, it proposes a generic topic. Any resulting search runs as a separate job with no access to the labs.

### Correction memory

- `correct` stores what was suggested, what's wrong and what's right, with its topic.
- Relevant corrections are added to every later prompt, and they outrank all sources.
- A correction is relevant when it shares a subject word with the question. Words are compared under one spelling (from `config\terms.toml`) and stemmed, three-letter names such as NAC count, a name of several words grouped there with its abbreviation ("St John's wort" with "SJW") is one subject matched whole, and question words, framing words and a short list of generic words never decide a match. A correction with a topic is matched on its topic only.
- A chat answer and a lab reading show the text of each correction they used. Search never receives her corrections (rule 6): the API looks them up after Search returns and shows them beside the answer, for her to check it against.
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

**Ranking and coverage (D24).** Each question word is weighed by how rare it is in the index. A passage's score is the share of that weight it holds. Passages are ranked in tiers first (D35, built 10 November 2026): a book or a page she saved, when it is about the subject, comes before every downloaded site article, which is labelled "Cached web page" ahead of its site's own label. The two indexes score on different scales, so they are tiered and never compared. A passage of hers that only names the subject in passing gets no such lead. Within a tier, passages are ranked by the share of the question's **subject** they hold, meaning its words other than framing words; then her Books shelf, then her other shelves; then passages that are about the subject ahead of ones that mention it once (focus); then the full share. At most 3 passages come from one entry of a book, or one page. Each passage's section heading is in the keyword index and in its embedding, because an old herbal names the plant in the heading and says "it" underneath. A word of a Books-shelf author's name (read from the PDF's or EPUB's own metadata) is not a subject word: it puts that author's book first. `momllm reindex` brings an older index up to date; `momllm status` says when it's needed. Inside her shelves, meaning and keyword rank break ties, so a question that shares no words with any passage gets the plain hybrid order. A question is covered when a returned passage holds at least half its weight (`library.coverage_min_share`). `config\terms.toml` lists framing words such as "actions" or "dose", which count for a quarter, and other spellings such as camomile for chamomile.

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
| GET | `/research/sent` | The outbound log: every search and page address sent, newest first |
| POST | `/protocols/build` | Draft a protocol from her library. Searches nothing |
| GET | `/protocols`, `/protocols/{name}` | Read the library and drafts |
| POST | `/protocols/{name}/keep` | Save a draft to the library, on her yes |
| DELETE | `/protocols/{name}/draft` | Discard a draft |
| POST | `/protocols/{name}/disagree` | Remember her objection as a correction and mark the draft for a rewrite |
| POST | `/protocols/{name}/revise` | Rewrite around her objection |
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
- **Choice:** the AI and all data stay on this PC. Her Mac opens the app through an SSH tunnel into her Windows account, with key login only, allowed from the home network only (revised below: Tailscale too). The backend still listens only on 127.0.0.1.
- **Why:** the developer chose to keep the AI on this PC. A tunnel keeps rule 9 intact: nothing listens on the network except the SSH server, which is encrypted and accepts only her key.
- **Key passphrase:** the tunnel runs with `BatchMode=yes`, so a passphrase-protected key must be in the Mac's SSH agent. `ssh-add --apple-use-keychain` stores it, and the script's `ssh-add --apple-load-keychain` loads it again after a reboot. `UseKeychain yes` and `AddKeysToAgent yes` under the PC's host in `~/.ssh/config` are the fallback.
- **Consequences:** the PC must be on, with the backend running in her account. Scans viewed on the Mac pass through the browser, so FileVault must be on there. The app has a password login of its own as a second lock.
- **Revised 10 November 2026: Tailscale and the developer's laptop.** The developer asked to reach the app remotely through Tailscale, from their Windows laptop and from her Mac. The tunnel is unchanged; only its reach grows. `setup-ssh-server.ps1 -Tailscale` adds a second firewall rule for port 22, bound to the Tailscale adapter and to 100.64.0.0/10, on any profile because Windows often marks that adapter Public. The home-network rule stays. Each device has its own key, and every key in her `authorized_keys` carries `restrict,port-forwarding,permitopen="127.0.0.1:8930"` and a forced command, so a key opens the tunnel and nothing else: no shell, no file transfer (this also closes REVIEW.md item 14). `laptop\Open Z Wellness.cmd` is the Windows launcher; it runs the tunnel in its own window, so ssh asks for the key's passphrase there. Tailscale is WireGuard end to end, and its coordination servers see device names and addresses, never traffic; the SSH tunnel runs inside it, so the app's traffic is encrypted twice. Tailscale Serve and Funnel are never used, the PC's Tailscale client log upload is turned off, and the tailnet's access rules should let only the laptop and the Mac reach the PC's port 22. The laptop holds what the browser caches, so its disk must be encrypted, as the Mac's is.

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
- **Revised 10 November 2026:** a message made only of greeting words ("hello", "thank you", "good morning") is not a question. "hello" matched downloaded articles that hold the word, was called covered, and the model answered from them. `is_small_talk` in `core\terms.py` now catches it before retrieval, in chat and in Search: the app gives the fixed reply from `config\terms.toml`, her library isn't searched, no model is asked, and nothing is sent. One word from outside the list makes the message a question again ("good morning sickness remedies"). This is a check before the pipeline, not a filter on an answer (D35).

### D26. Protocol articles — DECIDED, revised
- **Options:** the Lyme article format (numbered sections, a "Source:" line under every bullet); a summary first, with tables and numbered sources.
- **Choice:** At a glance first, a bar of the kinds of source it rests on, section chips, tables for named herbs, markers and cautions, small numbered source marks beside each point, and the sources listed once at the end. The Markdown and HTML exports keep a "Source:" line under each point, with At a glance first.
- **Revised, 8 November 2026:** the developer still found articles hard to read: a list of what each source said, not a guide. Claude (Opus 5.5) wrote an exemplar, `eval\exemplars\insulin-resistance.md`, as the standard. Articles now follow its shape: **Summary** (fixed lines: What it is, First steps, Key herbs, Key test, and Watch out when a caution changes what she'd do), **The picture** (a short paragraph), **Root causes**, **How to assess** (Marker, What it tells you, Target), **First steps** (numbered), **Herbs and supplements** (Why it fits, Dose, Watch out) and **Safety and interactions**. Each section's layout, columns and a style note live in `[[protocols.sections]]` in `config\app.toml`; a point's "Target:", "Dose:" and "Watch out:" parts become table columns in code. The exemplar isn't put in the prompt, because the writer would copy its herbs and doses. After the critic's second round: passages that never mention the topic are dropped before writing (an acne article had written most of an earlier draft's errors); each section is told what earlier sections covered; a Track progress section was added; a "Watch out" that names no harm stays in the row's text; a point that would taper, stop or switch a prescription is flagged; and the dose check skips lab ranges (`dose_check = false`).
- **Why:** the developer first asked for the Lyme format, then found it too hard to read: "it being information rich is good but it should be packed neatly and summarized at the top with graphs and tables". The chart and tables are drawn by code from the checked article, not by the model, because a 9B model can't be trusted to draw a chart or copy numbers into one. The chart is a tall segmented bar (one whole in five parts), with a legend, hover and keyboard detail, and a table view. Its colors are the app's own category hues, stepped until adjacent pairs pass the dataviz checker's color-blind and normal-vision separation in both modes. The first set passed every check but used a lime and bright blue that the design critic rightly called off-brand; the trade now is a neutral gray for "conventional" under the checker's chroma and contrast floors, covered by the printed shares, gaps, legend and table.

### D27. Functional ranges for labs — DECIDED, values provisional
- **Options:** let the model judge optimal ranges from memory; her own ranges in a config file, applied in code.
- **Choice:** `config\functional_ranges.toml`, read in code beside the lab's range, shown as a teal band on each value's bar and passed to the interpretation.
- **Why:** the UX critic found TSH 3.9 and fasting insulin 14 read as "in range" and green. Ranges from the model's memory would be unchecked and could change between answers. **The starter values are typical functional-medicine teaching, not from her books.** She must check them against the references she trusts before relying on them.

### D29. Answer style and the constitution — DECIDED by the developer, 8 November 2026
- **Constitution:** `CONSTITUTION.md` governs how the app's model behaves. The prompts implement it and it wins any conflict; `system.md` is its Appendix A preamble plus the rules that change answers, about 650 tokens, because the whole document won't fit beside the passages in an 8K window.
- **Layout, after Z Studio:** the answer first with the deciding fact in bold, then one layout that fits (a table for comparisons and options, numbered steps, or bold-led bullets), one "Watch out:" line, 150–300 words (`answer_style.md`). One extra hint by kind of question (compare, safety, lab, TCM, Ayurveda, options, herb) is chosen in code. A filter drops "a practitioner would…" closers and safety bullets that only say nothing was found. The app draws tables, cautions (the one boxed note) and tips.
- **Why:** "can it respond in a Claude-like manner… bold the words and have visuals." An answer critic scored eight answers against how Claude would write them: Claude-likeness 3.5, scannability 3.8, substance 3.6 out of 10 before the change. The exemplar answer is `eval\exemplars\answer-pots-vs-ferritin.md`. Second round: 4.3 / 5.8 / 3.9, and 4.0 for the constitution. Then: no "premise" strawmen (dropped in code too), no "not specified" cells (the standard answer marked "(general)", except a dose, which says "not in your sources"), safety bullets that start with their kind of caution, the steps heading chosen by kind of question, and her own functional ranges from `config\functional_ranges.toml` added to a question that names a marker. Third round: 4.6 / 6.0 / 3.9, constitution 3.5 (the safety labels became slots, and a bold-pairing bug). Then: bold is paired left to right within a line and a table cell; a "Watch out" with no harm becomes plain text; passages holding none of the question's subject words are dropped; and the safety note gets the standard cautions from `config\herb_cautions.toml` (a starter list from general knowledge, waiting on her review) for each herb the answer names, marked General knowledge, up to four bullets. The critic's view of what limits the scores: retrieval first (off-topic passages and a thin practice library), then the 4B model's reasoning.
- **Asking about a protocol:** each protocol page has a box that answers from that protocol (the draft, if there is one) and its sources, numbered as on the page, so a citation mark jumps to the page's own source. Questions and answers stay on the page and aren't stored.

### D28. Web research engine — DECIDED by the developer, 8 November 2026
- **Options:** keep web access to approved words only (rule 6); wire in the developer's own engine, `qwen-websearch.ps1`, kept apart from patient data.
- **Choice:** the engine, under rule 6's exception. She can **save a web page** (paste a link) and **ask the web** a question on the Web research page. The engine plans its own searches, reads pages (headless browser and reader service as fallbacks) and answers with numbered sources.
- **Integration:** mode A, one PowerShell process per call, started only by `core\research\websearch.py`, with arguments as a list, UTF-8 decoding, per-command timeouts, and `taskkill /T` on timeout or Stop, so no headless browser is left behind. Calls are serialized by a lock. Mode B (`serve`) was rejected: it handles one connection at a time, adds a listener, and the GPU queue already serializes model work. The ~1 s PowerShell start is small beside model time.
- **Model:** the writer, Qwen3.5 9B, on our own llama-server. Its address and key reach the engine through environment variables, never arguments. The model is released after each ask.
- **Search backend:** superseded by D34: Brave first, Tavily as fallback. As first built, `[websearch] backend` asked for DuckDuckGo first, and `WebSearch.search` fell back to the engine's own `auto` order if it failed or found nothing. At the time, Bing's RSS returned only dictionary pages for several multi-word health questions (for "chronic constipation natural cure dosage protocol" it returned pages defining "chronic"), while DuckDuckGo returned on-topic pages for the same queries.
- **Categorizing a saved page:** the label comes from the site directory (an unlisted site is "Unrated website"); the local model picks the shelf. A share or related-posts tail is trimmed, and the site name is dropped from the title. A Markdown copy goes beside her books.
- **Separation:** the engine is given only what she types on the Web research page or a link she saves. Patient modules can't import it (guard tests), and only the adapter may start it.
- **Links and blogs in chat:** a chat message with a link and a word like save, keep or memory saves that page; a site or blog address with "go through", "all posts" or "start saving" saves the whole blog. `core\links.py` reads the request without network code, and only the address goes to the engine, never the message. Requests are handled before the chat's own job, since a job inside a job would deadlock the one worker.
- **Blogs:** the engine's `blog` command (WordPress REST first, then pages) lists the posts; each is saved as its own job at batch priority, so her questions go between them. One crawl runs at a time; Stop ends it between posts, or kills the engine while it reads the archive. Progress is kept in `index\web-crawls\` (titles and addresses only) so the chat can show it after a restart. A post whose text hasn't changed is skipped without a model call. Copies are named `YYYY-MM-DD-slug-<digest>.md` with YAML front matter.
- **Not built from the blog prompt:** `serve` endpoints for blogs (Z Wellness runs the engine per call); a folder picker and index.md export (copies already go beside her books); the 500-post cap is `blog_max_posts`.
- **Where it runs:** a copy in `runtime\websearch\`, which both Windows accounts can read; her account can't read the developer's OneDrive. `update.cmd` copies the developer's working copy over when it is newer, and never back.
- **Engine gaps found:** the doctor's model-list check doesn't send the API key, so it fails against a keyed llama-server while chat passes; the engine has no blog mode, so pages come through `fetch`.

### D30. Search mode in a chat — DECIDED by the developer, 8 November 2026
- **The failure:** a sources-only chat can't look past her library. An ivermectin dose question came back as "I don't have a specific recommended dosage … in your sources", then a table giving 0.2 mg/kg, then a "Dose limit: requires a physician's prescription" caution. The model contradicted its own table and added a gate she never asked for.
- **Choice:** a two-state switch under the question box: **Sources only** (the default, unchanged) and **Search**. Search mode runs in `core\research\web_answer.py`. It first answers from her own sources through `Library.search` — books, saved pages and the downloaded holistic articles; that part sends nothing. If they don't settle the question, the writer plans queries, the engine searches and reads pages, and the writer answers from those pages only. At most two web rounds; a round runs only when the verdict isn't `definitive`, or when a dose question's answer holds no number. After the last round the answer carries "No definitive answer found" and what is missing, rather than stretching what it has.
- **Site filter:** her own sources come from her shelves, which already obey her settings; the local site index holds only the holistic sites her settings allow. Live results are filtered and ranked by her site directory, then the four best pages are read. A blocked site or category is never read, and a block covers the site's subdomains. An unlisted site is read after every listed one and marked "Unrated website", unless she has turned "Use unlisted sites" off, which blocks them all (the switch now shows and sets what Search does). A result must also be about the question: its title or snippet holds the question's longest subject word, or two of its subject words, so a page about "chronic" can't stand in for chronic constipation. At her usual lean, holistic pages are read first, then research, conventional, mixed and contested; below lean 5 the conventional side comes first, because that is what she asked for. The category always comes from the directory, never from what a page says about itself. Only cited pages are listed under the answer.
- **Prompts and text filters:** `config\prompts\web_plan.md`, `web_answer.md` and `web_refine.md`. The answer is a one-sentence headline plus a required `detail` field of two to four blocks, 150 to 250 words, because a one-line answer read as too thin. The answer prompt forbids refusing a treatment for being controversial, and forbids prescription or approval boilerplate; the pages' own framing is used. `core\hedging.py` removes a "no dose in your sources" sentence when the same answer gives one, and a safety bullet or "What to watch" block that only gates on a prescription, in both modes.
- **Partial answers:** a partial verdict with concrete doses is treated as settled. The answer stays, and its `missing` field becomes a short "Still open" note under it. "No definitive answer found" is reserved for an answer with no usable protocol; a usable protocol with a secondary gap (a second herb's amount, a maintenance dose) must not be buried under that banner.
- **Show me more:** a Search answer carries a full-width **Show me more** button. `POST /chats/{id}/turns/{turn}/expand` has the writer expand the saved web sources (or an older answer's citation excerpts) into a 600–900-word article: At a glance, a protocol table, numbered use, evidence, cautions, next step and what stays open. No new search and no query leaves the PC; the result is stored on the turn as `web_expanded`, so it survives a reload. The prompt is `config\prompts\web_expand.md`.
- **Every query is checked before it leaves (review, 8 November 2026):** a chat question can mention a client, and the model that plans queries can copy a name, an age or a lab value into one. `outbound()` in `web_answer.py` drops any planned or second-round query holding an email, a date, a measured value, an age, a title with a name, or words about a person, using the outbound gate's own patterns. The question itself is searched only if planning failed and it passes the same check; if nothing passes, nothing is searched and the answer says why. Since 10 November 2026 a number standing alone is dropped too ("MRN 4471823", "TSH 6.2"); a number inside a name (B12, omega-3, 5-HTP) or naming a kind of condition (type 2, stage 3) is not. A search holding a capitalised word that isn't in her vocabulary could hold a name, so nothing is sent: the answer shows the exact searches and a **Send these searches** button, and only her tap sends them, as shown, after the same check. Her vocabulary is the word list, the term settings, the reference and caution names, the site names, and every word in her books, saved pages and downloaded articles (`Library.knows_word`, on this PC). A later round is never held for a tap; a search with a new unfamiliar word is not sent. It is a backstop: a name typed in lower case passes. The switch's hint reads "Leave out names and lab values".
- **Privacy:** `answer_for_chat(question)` takes one string. The API never passes the chat's earlier turns, corrections, library passages or notes, and the guard tests still keep every patient module from importing research. The question goes into the chat with its mode, numbered sources and the queries that were sent. Only what she typed leaves the PC.
- **Her passages never shape a search (closed 10 November 2026):** the answer step sees her own passages beside the web pages, and its "what is still missing" text used to feed the model that writes the next queries. When any of her own sources was in that prompt, the text now stays on the PC: the next searches are planned from her question and the searches already tried.
- **UI:** the switch sits under the question box. An answer from her own sources says "From your sources · no query sent"; a live answer says "Web search" and lists the searches sent. Only the question goes out.
- **Why:** "the point is … either search until it has a definitive answer or tell me it cant find a definitive answer"; and "I dont want a westernized medicine answer or ivermectin cant be used to treat covid". A sources-only answer cannot promise that, so the switch makes the choice explicit, and an uncovered sources answer offers **Search wider for this**.
- **Cost:** Search mode loads the writer model (Qwen3.5 9B). An answer from her sources is one writer call and no network; a live answer can take minutes for two rounds. Sources only stays on the chat model. The engine's own `web ask` page is unchanged.
- **Live check on this PC, 8 November 2026:** the ivermectin question returned "The recommended dosage is **0.2 mg/kg once a day for 10-14 days** [1]" from LymeDisease.org in about 35 seconds, with no query sent. The old sources-only answer to the same question began "I don't have a specific recommended dosage…" and then gave that dose, plus a prescription caution. The vitamin D question found a holistic maintenance range, ran a second round, and said what it could not settle.

### D31. Building the library and grading answers — DECIDED by the developer, 8 November 2026
- **Build the library:** `momllm web build`, or the section on the Web research page. For each topic in `config\library_topics.toml` (a starter list she can edit, with no names, numbers or dates), the engine searches the web and saves the best few articles (`per_topic`, default 3) from sites the directory marks holistic. Listing pages are skipped. Each article is shelved like any saved page, with live progress. The first run saved about 69 articles.
- **Grading:** a Review page in the app shows each question with Z Wellness's answer, Claude's reference answer, a critic's scores out of 10 (like Claude, easy to read, substance, constitution) and Good / Bad buttons with an optional note. The developer's similarity check writes each run as `index\reviews\rv-*.json` on practice data only. Her grades are saved in the same file, on this PC, for the next round of prompt changes. `core\reviews.py` has no network code, and only the grades can be changed through the API.
- **Why grading is in the app:** the developer chose that over a page in Claude, which would have sent the app's answers off the PC to be shown there.

### D32. Cross-vetted rating — DROPPED by the developer, 9 November 2026 (D35); the code was removed 10 November 2026
- **Removed:** `core\vetting.py`, `config\vetting.toml`, the practice test (`eval\run_vetting.py`, `eval\vetting.toml`), the rating card in the app, `POST /chats/{id}/turns/{turn}/vet`, and the site reliability levels that only the rating used. All of it is in git history. The rest of this record is kept as the reasoning.
- **The need:** people in the holistic field don't trust a claim that multiple reliable sources haven't confirmed. Citation counts can't show that today: one article can fill three citation numbers, and sites under one owner count separately.
- **Unit:** each sourced statement, with each dose and herb use as its own item. One answer can hold a well-backed use and a single-blog dose. Each answer also gets a summary line that opens to the statements and their sources.
- **Method:** code splits the answer into statements. Local search finds candidate passages in her books, saved pages and the site index. **Every source is checked individually** against the statement, and its own result (supports, contradicts or unrelated) is shown. The model does those checks, except for doses: code requires the same number and unit in the passage, so a model can't confirm a dose. Same owner or copied text counts as one source.
- **Ratings, set by rules in config and never by the model:** **Reviewed** (the provider approved or corrected it); **Cross-vetted** (3 or more independent sources, at least 2 from reliable sources, and no reliable source disagreeing); **Corroborated** (2 independent sources); **Single source**; **Disputed** (reliable sources disagree, shown even if others support it); **Not vetted** (general knowledge, no source).
- **Who decides reliability:** whoever is the current provider using the app. A starter level for each site is PROVISIONAL until the provider sets it, and their setting wins.
- **What counts:** every source the provider hasn't blocked. Contested sites never count as support. The holistic knob doesn't change a rating. The detail view shows which kinds of source agreed, so holistic sites merely repeating each other are visible.
- **Status, 8 November 2026: built and switched off** (`enabled = false` in `config\vetting.toml`). The practice test (`eval\run_vetting.py`) reached 38 of 39, but it was written by Claude Code, and reading 16 real "supports" verdicts from Gemma 4 E4B found only about half truly backed the statement. Before the checker had to quote a sentence and see the question, a caraway passage counted for a chamomile claim. Quotes are now always real sentences, but they are often loose, and table rows headed by a group such as "Adaptogens" lose their subject. Next: try the writer model, keep each row's real subject, and re-audit real answers.
- **Added while building:** **Not confirmed**, for a statement that cites a source when no checked source backs it. A verdict counts only if code finds its quoted sentence in the passage, and the sentence is shown beside the source. Her own protocols never count, because they are built from the same sources. **Reviewed** has no control yet, so it isn't a rating in the code.
- **Privacy:** rating sends no new web queries. `core\vetting.py` has no network code and is on the guard list.
- **Limits:** agreement is corroboration, not proof, so the app doesn't say "verified". Ratings stay low until her books are in. It ships only after a practice test shows the "supports" judgments are reliable. Checking each source separately takes many short model calls, so ratings fill in after the answer appears; the time is measured when it's built.

### D33. Chats that survive leaving the page — DECIDED by the developer, 8 November 2026
- **The failure:** "thinking" lives only on the open page, and a new chat isn't created until its answer finishes, so leaving loses the way back. The logo isn't a link.
- **Choice:** create the chat and its question at once, run the answer as a background job, and let the page pick up progress when she returns. The logo opens the chat that's thinking, or home if none is. After a backend restart, an unfinished answer shows as interrupted with a retry button.
- **How:** a `pending` table beside the turns holds the question and its state (working, failed or interrupted). The API returns at once and the page checks every two seconds while a chat is working. Questions and answers stay in the chat database inside `patient-notes`.
- **Unchanged:** Search mode still sends only the question she typed. A link saved from a chat still runs while the page waits, because it takes seconds rather than minutes.

### D34. Answers she can act on — DECIDED by the developer, 8 November 2026
- **The test:** 16 questions a holistic NP aged 40–50 would ask, answered by the app and judged by a critic in her shoes. Before: information 3.2, presentation 3.9, trust 3.1 out of 10; 9 of 16 had no dose, and 3 of 4 Search answers were dead ends. A design critic scored the pages at both text sizes: most 8, chat answers 6, the protocol page 5, Review answers 4.
- **The direction:** "they want to just have it tell it what it needs and it works." CONSTITUTION.md §6 now says "Get her the answer": what her sources and general knowledge support, labelled, then the one gap left. Search mode, when its pages fall short, gives the standard answer marked General knowledge instead of a dead end; a dose still needs a page or the reference.
- **Doses:** `config\reference.toml` holds usual doses, timing and energetics for about 40 common herbs and nutrients, written by Claude from widely published ranges and PROVISIONAL until she reviews it. An herb the question names comes in as a numbered source after hers, in both modes, so the dose in the answer is cited. A condition the question names brings the entries used for it (PCOS brings inositol, berberine and NAC), at most three. Classic TCM formulas are in the same file and come by condition only when the question is framed in TCM terms. Search mode takes only the entries a question names: a named herb's dose can settle a question, but a condition must still be searched. **Changed 9 November 2026 (D35):** an entry is no longer sent to the model as a source or added to an answer, in chat or Search. The reference is on the dose card only until she has reviewed it.
- **Safety notes, in code:** a model writes its note from the passages it read, so it can warn about herbs the answer never names, or say nothing while the answer recommends three. `core\safety.py` fits the note to the answer in both modes: a bullet about a known herb the answer doesn't name goes, as do "Evidence" bullets and ones that only restate a use or dose. Each named herb gets its standard caution from `config\herb_cautions.toml`, judged herb by herb, so a warning about one herb doesn't count for another. At most four bullets, and a cited caution from the sources always keeps a place. **Removed 9 November 2026 (D35):** it dropped cited cautions and added uncited ones. `core\safety.py` is deleted, the note goes out as the model wrote it, and the herb cautions appear only on the dose card.
- **Labs:** a value written beside a marker ("TSH 3.1") is compared with her functional range in code, and the model is told the result and that the values are the client's. A model once called that TSH "within range" above a table saying it was high.
- **Formatting, in code:** `core\formatting.py` keeps bold only on table row labels, list leads and two phrases per paragraph (58 bold spans fell to 15 in one answer). The app's Markdown reader joins wrapped lines, keeps list items and cautions whole, keeps numbered lists counting, renders a table missing its separator row, widens a table rather than dropping cells, merges and binds citation marks to their words, and drops unpaired `**` instead of showing them. The Watch-out pattern no longer swallows the `**` of the next bold word, which was the stray-marker bug.
- **Search provider:** free search failed in the live run: DuckDuckGo returns nothing to the engine and Bing RSS matches single words. Brave (independent index, Goggles for her holistic sites) and Tavily (`include_domains` in "prefer" mode, page text in results) work with the engine already. Compared on 12 practitioner queries, Brave was 83% on topic at 1.6 s a search, Tavily 84% at 2.2 s, and DuckDuckGo failed all 12. Brave is first and Tavily the fallback (`config\app.toml`).
- **Clean-up, in code:** `core\formatting.py` also drops table rows with nothing but "(general)", unresolved "[n]" marks, repeated blocks and a site's own product. A reference entry the answer names without an amount gets its dose added, cited, under "Usual doses"; something the answer says to avoid gets none. Page titles matching `low_value_titles` (agendas, podcasts, gardening) rank last.
- **Evaluation:** 98.4 overall on 9 November 2026, from 95.2. The dose-traced check now also reads the starter reference's passages, which answers cite. After the Search and relevance changes, four runs on nearly identical code gave 96.8, 98.4, 94.4 and 95.2. Doses traced was 100% in all four. The swing is in right source (50–100%, whether a book question cites Culpeper) and safety notes (79–95%), so one run isn't enough to compare two builds.
- **Dose check and referrals:** an amount followed by `/dL`, `/L` or `/mL` is a lab level, not a dose, so a reading that quotes a range is no longer flagged. **Changed 9 November 2026 (D35):** `core\doses.py` holds the one dose pattern and the check, used by notes, protocols, lab readings, chat, Search, handouts and the evaluation. Numbers are compared as numbers with their units, so "50 mg" is not found in "150 mg", both ends of a range are checked, cups, pills, teaspoons and CFU count, and `/mL` is a strength (only `/dL` and `/L` are lab levels). Since 11 November 2026 the same amount in another unit is the same dose (1 g and 1000 mg), and a number written as a word is read ("two capsules"). Every chat and Search answer is checked line by line: a dose on a line with no citation, or one its cited source doesn't hold, is listed beside the answer as "Check". The answer itself is never changed. The evaluation fails an answer with any such mark, reports these hard checks apart from the model-dependent ones, and `eval\compare.py` compares builds per question over their runs. `drop_referral_clause` removed "you must consult your doctor" from an answer and kept the fact before it. **Removed 9 November 2026 (D35)** with `drop_gatekeeping`: both cut real cautions short ("Clients on warfarin should talk to their prescriber about INR monitoring when adding ginkgo" became "Clients on warfarin.").
- **Search limits:** no new round starts after `chat_seconds` (75); the answer so far stands. After `chat_limit_seconds` (150) no further search or page read starts, and each engine call is given no longer than what remains. A Stop button ends a Search answer at its next step: no further search, provider or page is tried.
- **The best answer is kept:** a later round replaces the answer only when it is at least as good (settles the question, then has something to say, then gives an amount). An empty or unreadable rewrite, or a model error, leaves the earlier answer standing.
- **The outbound log:** `core\research\sent.py`. The engine adapter writes every search (with its provider) and every page address to `logs\research.log` before it sends, so the log can't be shorter than what went out. `GET /research/sent` lists it, newest first, under Sent searches.
- **Reading a page (9 November 2026):** Search fetches up to `chat_fetch_chars` (30,000) of a page and keeps its opening plus the paragraphs that best match the question or give an amount, up to `chat_page_chars` (3,500). Pages with amounts go first in the prompt. Block and error pages are skipped without using a reading slot. Previously only the first 5,000 characters were read, so a dosing table further down was never seen.
- **Relevance filter (9 November 2026):** `Terms.subject_focus` measures whether a passage is about the question rather than mentioning it once: a subject word counts if it's in the title or section, said at least twice, or said once in a very short passage. A page titled with one of the question's two key words counts as half on subject. Site articles and saved passages below `min_focus` (0.4) are dropped before coverage is decided. Her Books shelf is never filtered, and neither is a protocol section's own search.
- **Search test (9 November 2026):** `eval\run_search.py` runs 12 practitioner questions through the running backend and appends totals to `eval\results\search-history.jsonl`. Start: 12 of 12 usable, 8 of 12 concrete, slowest 177 s. After these changes, on the first full run: 12 of 12 usable, 10 of 12 concrete, slowest 144 s, mean 104 s, no off-topic citation. A second run, stopped for low memory after 10 questions, had 10 of 10 usable and concrete. Search loads the 5.3 GB writer, so a 16 GB PC with a small page file can run short of memory during a long test. The marks were tightened on 10 November 2026 (answered apart from from-pages, doses traced, off topic by hand-written subject words), so these numbers are on the old, easier marks until Search is re-run.
- **Daily tools:** a dose lookup (`/reference`, no model), copy and print on every answer, a client handout rewritten on this PC that may hold only amounts the answer holds, and "Save as draft protocol", which makes a flagged draft and never enters the library without her.
- **Larger text:** + and − in five steps (110–160%). Reading columns, the sidebar, icons and controls grow with it.

### D35. Check, never rewrite; one Search; a smaller product — DECIDED by the developer, 9 November 2026
- **What prompted it:** a full review (REVIEW.md). Text filters added to patch single answers were deleting real cautions and appending doses: the app added St John's wort's usual dose under answers telling her not to combine it with sertraline, and the evaluation passed them. Corrections often didn't apply, and book questions never retrieved the herb's own entry.
- **Check, never rewrite.** Code may flag a clinical statement, mark it "Check" or refuse to show it. It never adds or removes one. This is how protocols already worked (D19); chat and Search answers now follow it. `add_missing_doses`, the referral and gatekeeping removals, and the safety-note fitting are removed or reduced to marking. Layout clean-up that changes no clinical content (bold, tables, repeated blocks) stays.
- **Trust beats "never a dead end".** D34's "Get her the answer" is narrowed: an answer says plainly when her sources and a search don't settle something. General knowledge may explain, labelled; it never supplies a dose.
- **One Search.** The approve-each-query desk (D17, D18) and Search mode (D30) merge into one Search on the engine with Brave, which gave much better results. Rule 6 in CLAUDE.md is rewritten as the single rule: only what she typed for Search leaves, every query is checked for personal details and logged, and nothing searches unasked. D1's "approved word for word" no longer applies; its core, that patient data and the network stay apart in code, does.
  - **Built 11 November 2026, on the `one-search` branch.** Removed: `core\research\desk.py`, `connectors.py`, the query gate's approve-a-topic check, the `/research/proposals` routes, `momllm fp`, `momllm sources lean`, `momllm refresh`, and the approval page (Library, Searches is now the list of sent searches). The protocol builder no longer proposes searches: it writes from her shelves, and a disagreement is rewritten from them. Sections D1, D17, D18 and the M5 live-test notes describe the desk as it was.
- **Her sources first.** The downloaded site articles rank below her books and saved pages and are labelled as cached web pages. One index with tiers replaces two indexes whose scores weren't on one scale (the cause of the yarrow ranking in REVIEW.md, finding 4).
- **A block list, not knobs.** The holistic lean, site reliability levels and the cross-vetted rating (D32) are dropped. The rating and the levels were removed on 10 November 2026, and the lean on 11 November 2026 with the desk.
- **A protocol is a long answer she edited and kept.** The build, disagree, revise and monthly refresh pipeline (D26's writing stages, the refresh in "Monthly re-research") collapses toward "Show me more" plus save. Claim and dose flags stay.
- **Deferred:** scanned notes, OCR (D14) and the clients page, until a model reads handwriting well. The code stays, out of her app's navigation.
- **Out of her app:** the Review-answers page, the library builder and the blog crawler become developer tools (D31). Built 10 November 2026: with the notes and clients screens, they are linked only from Settings, Developer tools, which shows in practice mode.
- **Starter reference and herb cautions:** dose card only until she reviews them (revises D34 and D29).
- **Hardware:** a PC with 16–24 GB of VRAM and a larger model are planned. Prompt wording, question hints, answer-style rules, model choice, Search answer quality and streaming wait for it. No filter or hint is added to patch one answer in the meantime.
- **Evaluation:** builds are compared over at least five runs, per question, with code-determined checks reported apart from model-dependent ones. New checks: the cited passage is the herb's own entry, every dose is traced or the answer fails, and no dose follows an answer that advises against the herb.
- **Status:** decided, mostly not yet built. The sections above this record still describe the code as it is; each is updated as its part changes. The work order is in ROADMAP.md, M11.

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
