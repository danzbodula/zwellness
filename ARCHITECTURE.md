# Architecture

Design detail and decision records. The rules are in [CLAUDE.md](CLAUDE.md). The plan is in [ROADMAP.md](ROADMAP.md).

## Components

```mermaid
flowchart TB
    subgraph FE["Front ends: no logic"]
        CLI["CLI: momllm"]
        UI["Phase 2 UI"]
    end

    API["Local API on 127.0.0.1<br/>token required"]

    subgraph CORE["Backend core"]
        PIPE["Notes pipeline<br/>watch, OCR, review,<br/>categorize, summarize"]
        LIB["Library<br/>ingestion, retrieval, answers"]
        QUEUE["GPU job queue"]
    end

    subgraph RUN["llama-server on 127.0.0.1"]
        CHAT["Chat model: GPU"]
        HW["Handwriting model: GPU"]
    end

    EMB["Embedding model: CPU"]
    CONF["Config files"]

    subgraph DATA["C:\MomLLM-Data"]
        NOTES["inbox, patient-notes"]
        BOOKS["books, index"]
    end

    CLI --> API
    UI --> API
    API --> PIPE
    API --> LIB
    PIPE --> QUEUE
    LIB --> QUEUE
    QUEUE --> CHAT
    QUEUE --> HW
    LIB --> EMB
    PIPE --> NOTES
    LIB --> BOOKS
    CONF --> CORE
```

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
    E --> R["Retrieve passages<br/>from book index"]
    R --> K["Rerank, if used"]
    K --> M{"Covered by<br/>her library?"}
    M -->|yes| A["Answer in the question's framework<br/>with book and page citations"]
    M -->|no| L["Say it isn't covered, then give<br/>a clearly labeled general answer"]
    A --> S["Separate safety and evidence note"]
    L --> S
```

### Books

`add-book` parses the file, detects scanned PDFs that need OCR, chunks the text with page numbers kept, embeds it on CPU and writes to the index. It reports each file as parsed or failed, by name and count only.

Retrieval combines keyword search, for exact Latin names, pinyin and drug names, with vector search for meaning.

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
| GET | `/books` | Books and their parse status |
| POST | `/books` | Add a book |
| GET | `/jobs/{id}` | Progress of a long task |
| GET | `/status` | Health, loaded model, queue, counts |

### Why no harness

We build our own RAG backend (D13). No harness covers the OCR and review pipeline, so our backend exists either way. Page citations are too important to depend on another project's bugs, and none of the harness UIs is simple enough for her.

If a harness is ever adopted, it goes behind `/ask` and `/books` as a backend, and the CLI and Phase 2 UI don't change. Using its own UI as her front end would split her work across two apps.

## Model loading for 6 GB VRAM

Confirmed by the M3 benchmark. The chat, handwriting and embedding models may not fit together, so the choice is to **load one GPU model at a time and run embeddings on CPU**.

| Model | Runs on | Loaded |
|---|---|---|
| Chat and summaries (D3) | GPU, with CPU offload if needed | On demand, unloads after an idle timeout |
| Handwriting (D14) | GPU, or CPU fallback | During a scan batch, then unloaded |
| Embeddings (D15) | CPU | During ingestion and for each question |
| Reranker, if used | CPU | For each question |

- A single job queue in the backend owns the GPU, so OCR and chat never compete for VRAM.
- The runtime is `llama-server` in router mode with `--models-max 1` (D16).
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
| `C:\MomLLM-Data\patient-notes\` | Scans and all derived records | Her account only | Full-disk |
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

### If a phone is used

A spare phone with no accounts signed in is cleanest. Turning off backup on her everyday phone stops it for her personal photos too. Menu names vary by version, so re-check these on the actual phone at M8.

**iPhone**
1. Settings, your name, iCloud, Photos: turn sync off.
2. Google Photos, if installed: profile picture, Photos settings, Backup: turn off.
3. OneDrive, if installed: Settings, Camera Upload: turn off.
4. Connect by USB cable, unlock the phone and tap Trust.
5. In File Explorer, open Apple iPhone, Internal Storage, DCIM. Copy the photos to `inbox\`.
6. Delete them from the phone, then from Recently Deleted.

**Android**
1. Google Photos: profile picture, Photos settings, Backup: turn off.
2. OneDrive, if installed: Me, Settings, Camera Upload: turn off.
3. Turn off any manufacturer gallery sync, such as Samsung Cloud.
4. Connect by USB cable and choose File Transfer on the phone.
5. In File Explorer, open the phone's DCIM\Camera folder. Copy the photos to `inbox\`.
6. Delete them from the phone, then from Trash.

Never move note photos by email, text message or a cloud link.

## Decision records

Status is DECIDED, PROVISIONAL or OPEN.

### D1. Local-only — DECIDED
- **Options:** cloud APIs; hybrid local and cloud; fully local.
- **Choice:** fully local and offline at runtime. Installs and model downloads may use the internet.
- **Why:** patient data may never leave the machine. A hybrid would need perfect routing every time. Smaller models are the accepted cost.

### D2. RAG over fine-tuning — DECIDED
- **Options:** fine-tune on her books; RAG; both.
- **Choice:** RAG first.
- **Why:** studies cited in the brief found retrieval over a curated library beats general models on herb and supplement accuracy. Fine-tuning isn't practical on 6 GB. RAG also gives page citations and lets her add books without retraining.
- **Revisit:** propose a LoRA fine-tune only if testing shows a gap RAG can't fix, and state the hardware it needs.

### D3. Chat model — PROVISIONAL
- **Options:** Gemma 4 E4B; Qwen3.5 4B; Qwen3.5 9B with CPU offload; Gemma 4 12B with CPU offload; Bonsai-2 9B.
- **Choice:** compare E4B, Qwen3.5 4B and Qwen3.5 9B with her books at M7. E4B stays the default until then. Gemma 4 12B is the slow fallback. Bonsai-2 is dropped.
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
- **Choice:** `llama-server`, Windows CUDA 12.4 build, with `--offline`, `--no-webui`, `--no-slots`, `--api-key-file`, `--reasoning off`, and router mode at `--models-max 1` using an `.ini` preset in `config\`. The backend frees the GPU with `POST /models/unload`.
- **Runtime lock:** note text passes through this server, and every account can reach 127.0.0.1. So its key file is readable only by her account, and `--no-slots` turns off the monitoring endpoint.
- **Why:** its flags match this design, and it updates only when we replace it. Ollama downloads updates automatically on Windows, ships cloud features that must be turned off, and has an open bug overestimating E4B's memory 3–4x.
- **Fallback:** Ollama with `OLLAMA_NO_CLOUD=1`, if a needed model won't run on llama.cpp.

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
