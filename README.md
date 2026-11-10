# Z Wellness

A local AI assistant for a holistic nurse. The model runs on this PC. Patient data never leaves it.

The app is called Z Wellness. The code, the `momllm` command and the `C:\MomLLM` folders keep the working name, because her account's folder locks and every script point at them.

It transcribes scanned notes, answers questions from her sources, researches topics she approves, writes protocol articles into a growing library, interprets labs, and remembers her corrections.

Rules and purpose are in [CLAUDE.md](CLAUDE.md). The design is in [ARCHITECTURE.md](ARCHITECTURE.md). The plan is in [ROADMAP.md](ROADMAP.md).

To try it on fake data, double-click `start.cmd` and follow [TRY-IT.md](TRY-IT.md).

## Setup

This is a Phase 1 developer setup. Use fake data only until the M8 checklist passes.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\fetch-models.ps1
uv venv --python runtime\python\cpython-3.12.16-windows-x86_64-none\python.exe
uv sync
$env:MOMLLM_ENV = "dev"
uv run pytest
```

`MOMLLM_ENV` has no default, on purpose. `dev` uses `dev-data\`. `prod` uses `C:\MomLLM-Data` and refuses notes and labs until `hardening_passed` is true in `config\app.toml`.

Start the backend in one window, and run commands in another:

```powershell
uv run momllm serve
```

## Commands

### Research and protocols

| Command | What it does |
|---|---|
| `momllm fp "MCAS mast cell"` | Quick search. Shows the exact words and sends them only if you say yes |
| `momllm sources` | Lists every source and website, its category, and whether it's on |
| `momllm sources lean 7` | Turns the holistic knob: 0 conventional only, 5 balanced, 10 holistic only |
| `momllm sources block <name>` | Blocks a source, website or category, such as `contested` |
| `momllm sources allow <name>` | Allows it again |
| `momllm sources unknown true` | Lets web search read websites that aren't in the directory |
| `momllm crawl` | Downloads the holistic sites' articles for local search. Sends no search words. Later runs fetch only changes |
| `momllm crawl --site chriskresser.com --max-posts 200` | The same, for chosen sites, with a limit |
| `momllm protocol "insulin resistance"` | Proposes searches for your approval, writes an article, and asks before saving |
| `momllm protocol "MCAS" --focus "adult"` | The same, with a focus |
| `momllm disagree <name> "why it's wrong"` | Remembers the objection, proposes alternative searches, and rewrites the draft |
| `momllm disagree <name> "why" --section "Herbs and supplements"` | The same, for one section |
| `momllm protocols` | Lists the library and drafts |
| `momllm protocols <name>` | Reads one protocol, and offers to save it if it's a draft |
| `momllm refresh` | Re-researches saved protocols older than a month, and offers any update |
| `momllm refresh <name>` | Re-researches one protocol now |
| `momllm discard <name>` | Throws away a draft. The saved version stays |
| `momllm protocol-ask <name> "why berberine?"` | Asks about one protocol, answered from its own points and sources |

Readable HTML copies are in `protocols\<name>\protocol.html`.

### Web research

These use the developer's web-search engine, `qwen-websearch.ps1`. Its path is `[websearch] script` in `config\app.toml`. It's given only the words typed here or the link being saved.

| Command | What it does |
|---|---|
| `momllm web save <url>` | Reads the page, puts it on a shelf, labels it from the site directory, and adds it to the library |
| `momllm web ask "<question>"` | Researches the question on the web and answers with numbered sources. `--depth quick`, `standard` or `deep` |
| `momllm web search "<words>"` | Shows web search results |
| `momllm web doctor` | Checks the engine: model, search, browser and page reading |
| `momllm web blog <url>` | Goes through a blog and saves every post. `--newest 10` saves only the newest 10 |
| `momllm web build` | Builds the library from the topics in `config\library_topics.toml`, saving articles from holistic sites only. Ctrl+C stops it |
| `momllm web cancel` | Stops a running web search. Ctrl+C does the same |

In the app, they're on **Library, Web research**. In a chat, paste a link with "save this" to save it, or a blog's address with "go through the posts" to save them all; the chat shows each post as it's saved.

**Library, Review answers** shows Z Wellness's answers beside Claude's, with a critic's scores, for you to mark Good or Bad. Your grades stay on this PC and guide the next round of prompt changes.

The box under a chat has two modes. **Sources only** (the default) answers from her shelves, books and saved protocols. **Search** first answers from her own sources — books, saved pages and the holistic articles she has already downloaded — and that part sends nothing. If they don't settle the question, it plans its own web searches, reads pages from the sites her directory allows, and answers with numbered sources. It reads holistic sites first, obeys her blocked sites and holistic knob, and reads unlisted sites last unless she has turned those off. Only the question she types leaves this PC; earlier turns, notes, labs, books and corrections stay. A search with a lone number is never sent, and one with a word that could be a name is shown to her first and sent only on her tap. Every search and page address sent is in the outbound log, listed under Sent searches. A second round runs only when the first didn't settle the question. If it still can't, the answer says **No definitive answer found** and what is missing, rather than stretching what it has. A partial answer that gives concrete doses counts as settled: it shows the protocol, with the remaining gap in a short **Still open** note rather than a banner over the whole answer.

A Search answer also has a full-width **Show me more** button: it writes a longer, sectioned protocol from the same saved pages, with no new search, and keeps it on the answer for when she comes back. The answer shows the searches it sent, or says no query was sent, and links every source it used. When a sources-only answer is uncovered, a **Search wider for this** button repeats the question in Search mode.

### Questions

| Command | What it does |
|---|---|
| `momllm ask "question"` | Answers from shelves and saved protocols, with citations |
| `momllm add-book <file>` | Adds a book. PDF, EPUB, HTML, text or Markdown |
| `momllm reindex` | Brings the library's index up to date after an upgrade. `momllm status` says when it's needed |
| `momllm add-book <file> --shelf Supplements --label examine --url <link>` | Adds a saved page with its shelf, evidence label and link |

Shelves: Books, Supplements, Conditions, Protocols, Safety and Interactions, Labs and Biomarkers.

Labels are in `config\sources.toml`.

### Labs

| Command | What it does |
|---|---|
| `momllm labs report.pdf --context "symptoms and medications"` | Extracts values from a text PDF for review |
| `momllm labs --text "Ferritin 18 ng/mL (30-300)"` | The same, with typed values |
| `momllm labs-ok <lab-id>` | Confirms the values are right |
| `momllm interpret <lab-id>` | Interprets reviewed labs offline, with suggested treatments |

### Memory

| Command | What it does |
|---|---|
| `momllm correct "what's right" --wrong "what it said" --topic "kava"` | Teaches a correction. It applies to every later answer |
| `momllm correct "what's right" --protocol-name <name>` | The same, and marks that protocol as needing an update |
| `momllm memory` | Lists corrections |
| `momllm forget <id>` | Deletes a correction |

### Notes

| Command | What it does |
|---|---|
| `momllm scan` | Processes the inbox. Scans must be JPG or PNG |
| `momllm notes` | Lists notes with status and flags |
| `momllm review <note-id>` | Opens the scan and transcription, then asks you to approve the text |
| `momllm summarize <note-id>` | Categorizes and summarizes a reviewed note |

### General

| Command | What it does |
|---|---|
| `momllm serve` | Starts the local API on 127.0.0.1 |
| `momllm status` | Shows health and counts |
| `momllm set-password` | Sets the password for the app in her browser. Stored only as a hash |

## The app

Z Wellness is a web app in `ui\`. The backend serves the built copy from `ui\dist`, so there's nothing else to start.

1. Build it once, and after any change to `ui\`: `cd ui`, then `npm run build`. Node is in `runtime\node`; put it on the path first with `$env:Path = "C:\MomLLM\runtime\node;" + $env:Path`.
2. Set the app password with `momllm set-password`. On practice data, set `MOMLLM_ENV=dev` first; that password is separate from hers.
3. Start the backend (`start.cmd`, or `momllm serve`) and open http://127.0.0.1:8930 in a browser.

To put changes live, double-click `update.cmd` (or run `update -Commit "what changed"`). It runs the tests, builds the app and restarts the backend in the background, and stops at the first failure without changing anything. The Mac needs nothing: reload the page in Safari.

It stays in the browser, with no wrapper. On her Mac, Safari's **File, Add to Dock** gives it its own window and icon.

Each answer has **Copy**, **Print**, **Client handout** (a plain-language page written on this PC, holding only amounts the answer gave) and **Save as draft protocol** (a flagged draft that joins the library only if she keeps it). **Stop** ends a Search answer while it runs. **Library, Dose lookup** finds an herb, formula or condition in `config\reference.toml` at once, with its cautions.

## Using it from her Mac

The AI stays on this PC. The Mac reaches it through an SSH tunnel, on the home network, or from anywhere over Tailscale (see below).

1. On the Mac, make a key: `ssh-keygen -t ed25519 -f ~/.ssh/z-wellness`. If you give it a passphrase, run `ssh-add --apple-use-keychain ~/.ssh/z-wellness` once so the script can unlock it after a reboot.
2. Copy `~/.ssh/z-wellness.pub` to the PC. In an admin PowerShell, run `scripts\setup-ssh-server.ps1 -PublicKeyFile <that file>`. You run this yourself; it changes system settings.
3. On the Mac, save the PC's address with `echo 192.168.1.30 > ~/.z-wellness-pc`, using the address the script printed.
4. Copy `mac\open-z-wellness.command` to the Mac and run `chmod +x` on it. Double-click it to open the app, and sign in with the app password. The script loads the Keychain copy of a passphrase-protected key itself.

If the Mac asks for the passphrase again after a reboot, put this in `~/.ssh/config`:

```text
Host 192.168.1.30
    AddKeysToAgent yes
    UseKeychain yes
```

## Using it remotely, over Tailscale

The same tunnel, reached through your tailnet instead of the home network. Nothing new listens on the PC: the backend stays on 127.0.0.1, and only SSH on port 22 is opened, on the Tailscale adapter only. Each device gets its own key, and every key opens the tunnel and nothing else (no shell, no file transfer).

On the PC (you do these yourself; they change system settings):

1. Install Tailscale from tailscale.com and sign in. In the admin console, turn off **key expiry** for the PC so it doesn't drop off the tailnet.
2. Turn off Tailscale's log upload on the PC: set the system environment variable `TS_NO_LOGS_NO_SUPPORT` to `true`, then restart the Tailscale service.
3. In an admin PowerShell, add each device's key with `-Tailscale`:
   `scripts\setup-ssh-server.ps1 -PublicKeyFile <device's .pub file> -Tailscale`.
   Run it once per device. Keys already there are kept and made tunnel-only. It prints the PC's Tailscale address (100.x.y.z).
4. In the tailnet's access controls, let only your laptop and her Mac reach the PC, on `tcp:22`. Never turn on Tailscale **Serve** or **Funnel** for this PC.

On your Windows laptop:

1. Install Tailscale and sign in to the same tailnet. Turn on disk encryption (Settings, Privacy & security, Device encryption, or BitLocker): the browser caches what the app shows.
2. Make a key: `ssh-keygen -t ed25519 -f "$env:USERPROFILE\.ssh\z-wellness"`. Give it a passphrase; the launcher asks for it each time.
3. Copy `z-wellness.pub` to the PC and run step 3 above with it.
4. Save the PC's Tailscale address: `Set-Content "$env:USERPROFILE\.z-wellness-pc" 100.x.y.z`.
5. Copy the `laptop\` folder to the laptop and double-click **Open Z Wellness.cmd**. Keep its window open while you use the app; close it to disconnect.

On her Mac: install Tailscale, sign in to the same tailnet, run step 3 on the PC with her existing key, and put the PC's Tailscale address in `~/.z-wellness-pc`. It works at home and away, so the home address is no longer needed.

The PC only allows key logins from the `mom` account, and only a tunnel to the backend. The firewall rule covers the home network and never the internet.

## Adding a research source

1. Get approval to add the host.
2. Add an entry to `config\sources.toml`.
3. If the API is new, add a function to `src\momllm\core\research\connectors.py`.
4. Run `uv run pytest`. The guard tests check that every source has a connector and every host is listed.

## Tuning search

Questions are matched to passages by their words, with rare words weighing most (ARCHITECTURE.md, D24). `config\terms.toml` holds the lists you can extend:

- **framing:** words that say what kind of answer is wanted, like "actions" or "dose", rather than what it's about. They count for a quarter.
- **spellings:** other spellings of one word, like camomile and chamomile, so old and British herbals are found.
- **small_talk:** greeting words. A message made only of these ("hello", "thank you") gets `small_talk_reply` from the app itself: nothing is searched, no model is asked, and in Search mode nothing is sent.

Re-run the evaluation after changing framing or spellings.

## Product names in protocols

`config\products.toml` lists brand and shop product names, such as "Cortisol Defense". A protocol point that names one is flagged "Check", so it can't reach the library unnoticed. Add any you see.

## Functional lab ranges

`config\functional_ranges.toml` holds her optimal range for each marker (ARCHITECTURE.md, D27). Labs are read against it as well as against the lab's own range: a value inside the lab's range but outside hers shows as "Below optimal" or "Above optimal", and the interpretation reads it that way. A range applies only when the report's unit is in its `units` list.

**The values shipped are starter values, typical of functional-medicine teaching, not from her books.** She should check each one against the references she trusts. Changes apply the next time a lab is opened, with no restart.

## Evaluation

Stop the backend first, because the evaluation starts its own models.

| Command | What it does |
|---|---|
| `uv run python eval/run_eval.py` | Runs every question, correction pair and lab panel, and prints pass rates |
| `uv run python eval/run_eval.py --label qwen4b --chat-model Qwen3.5-4B-Q4_K_M.gguf` | The same with another chat model |
| `uv run python eval/run_eval.py --label v2 --system-prompt variants/system-v2` | The same with another system prompt |
| `uv run python eval/run_eval.py --only framework,interaction` | Only some kinds of question; `memory` is the correction pairs in `eval\corrections.toml`, `labs` the panels |
| `uv run python eval/compare.py before after` | Compares two builds question by question over their runs. Run each build at least five times under one label first |
| `uv run python eval/run_search.py --label <name>` | Runs 12 live Search questions through the running app and prints marks and totals |

Questions are in `eval\questions.toml`, and anyone can add to it. Answers and a score sheet for people to fill in go to `eval-answers\` in the data folder. Totals go to `eval\results\history.jsonl`. The made-up lab panels are removed from the labs list once scored; their records stay in `eval-answers\`.

## Scripts

| Script | What it does |
|---|---|
| `scripts\fetch-models.ps1` | Downloads models and verifies checksums |
| `scripts\bench-models.ps1` | Measures speed and memory |
| `scripts\smoke-chat.ps1` | Checks the server binds locally and needs its key, then asks made-up questions |
| `scripts\make-fake-note.ps1` | Draws a fake note for pipeline testing |
| `scripts\check-hardening.ps1` | Checks what it can of the M8 security checklist. Run it yourself, from both accounts |
