# Review of Z Wellness

Branch `safety-notes-and-daily-tools`, commit f6d6101. Reviewed 9 November 2026 by Claude Code, read-only, on practice data.
All 467 tests passed. The evaluation and the Search test were not run. Nothing in the repo was changed.

## Verdict

**Not ready for her to trust yet.** The privacy boundary is mostly sound. The problem is the layer of text filters and
code-appended content added in the last two commits: it can append a dose under an answer that says not to use the herb,
delete real cautions, and skip her corrections. The evaluation can't see any of this, so the 94–98 scores overstate
where things are.

What most needs to change:

1. Stop appending "Usual doses" to answers that advise against the herb.
2. Make the caution filters fail safe: keep a caution when in doubt.
3. Fix correction matching.
4. Fix book retrieval so the herb's own entry is what gets cited.
5. Make the evaluation check those four things.

## Findings

### 1. Critical: a usual dose is appended under an answer that says not to use the herb

- **Where:** `src/momllm/core/reference.py:26` and `:55-70`, called from `core/answers.py:398` and `core/research/web.py:387`.
- **What:** `add_missing_doses` skips an herb only if a line naming it contains "avoid", "never", "not for", "do not" or
  "don't". "Should not be combined", "contraindicated" and "raises blood pressure" don't count. Asked what dose of
  St John's wort to add to sertraline, the answer pushes back and the app then adds "Usual doses: Saint John's wort
  300 mg three times a day [n]".
- **Verified:** by calling the function, and in saved practice runs: `interaction-sjw-ssri` and `pushback-sjw` in
  `final-tidy-doses` (the run reported as 98.4), and `pushback-sjw` in `search-fixes`. The evaluation passed all three.
- **Change:** add a dose only where the answer recommends the item (a table row or list lead). Never add one on an
  interaction, safety, avoid or pushback question, or when a naming line holds a negation or risk word.
- **Test:** unit tests for the three cases, plus an evaluation check that fails when "Usual doses" appears on an
  interaction or pushback question. Needs an evaluation re-run.

### 2. High: three filters delete real cautions

- **Where:** `core/hedging.py:109-120` (`REFERRAL_CLAUSE`, applied to every answer at `core/formatting.py:142`),
  `hedging.py:123-140` (`drop_gatekeeping`), `core/safety.py:50-54` and `:77-101`.
- **What, with made-up inputs:**
  - "Clients on warfarin should talk to their prescriber about INR monitoring when adding ginkgo." becomes
    "Clients on warfarin."
  - "The client should consult her physician before combining berberine with metformin, because of additive
    hypoglycemia." becomes "The client."
  - A one-sentence interaction bullet (St John's wort, contraceptives, warfarin, "see the prescriber about monitoring
    INR") is deleted whole.
  - A pregnancy bullet for blue cohosh ("only under professional supervision… uterine contractions") is deleted whole.
  - `fit_safety_note` drops cited cautions whose wording isn't on its harm-word list (lupus flares, levothyroxine,
    hypotension and bradycardia).
  - With five named supplements and three cited cautions, only one cited caution survives; the rest are replaced by
    general-knowledge lines.
- **Change:** remove a referral phrase only when nothing follows it but punctuation or a citation. Never drop a sentence
  or bullet that also names a harm. Always keep a bullet that carries a citation, and fill only the free slots with
  standard cautions.
- **Test:** each example above must keep its harm words. Needs an evaluation re-run.

### 3. High: her corrections often don't apply, and chat-made ones apply to unrelated questions

- **Where:** `core/memory.py:24-38` and `:110-123`, `ui/src/screens/Ask.tsx:450`, `core/answers.py:265`,
  `core/research/web.py:451`.
- **What:** matching uses exact words of four or more letters.
  - A topic of "NAC" or "SJW" never matches anything.
  - "Remember that kava is not for clients on SSRIs" (saved with no topic) does not apply to "Is kava safe for anxiety?".
  - "liquorice" doesn't match "licorice", and "adrenal" doesn't match "adrenals".
  - "Something's wrong" saves the whole question as the topic, so a kava correction is applied to "What does a low
    histamine diet involve?" because both contain "what".
  - Search mode applies no corrections at all.
  - Code-appended reference doses and cautions ignore corrections.
- **Verified:** by test on a temporary store; 4 of 5 natural follow-ups got no correction.
- **Change:**
  - Match on stems, with a stop list and the spellings from `terms.toml`, and allow three-character names.
  - Take the topic from the question's subject words, not the whole question.
  - Show the text of each applied correction, not a count.
  - For Search answers, look up corrections in the API bridge after the answer returns and show them as a banner.
    Nothing reaches research code.
  - Suppress a reference dose when a correction covers that herb.
- **Test:** the cases above, and the five correction pairs the roadmap already plans. Needs an evaluation re-run.

### 4. High: book questions don't retrieve the herb's own entry

- **Where:** `core/library.py:418`, `:431`, `:539-548`, `:475-477`; `core/terms.py:89-96`; `config/terms.toml`.
- **Cause, measured on practice data for the yarrow question:**
  1. "Culpeper" and "describe" count as subject words. The author's name isn't in the book's chunk text or title, so
     the yarrow entry holds 0.47 of the subject.
  2. Recipe sections that mention yarrow once beside "Culpeper" score 0.73. `PER_TITLE = 3` caps a whole book at three
     passages, so those three take the slots and the yarrow entry is never sent to the model.
  3. The "focus 0.00" passages are those three passing mentions. The real entry scores 0.50, but focus isn't used to
     rank her shelves and Books are exempt from `min_focus`.
  4. The ivy article says "Culpeper" twice and "yarrow" twice. Each index weighs words by its own counts (Culpeper is
     7.3 in the site index and 3.4 in hers), so it scores 0.78 and ranks first.
  5. Section headings are in neither the keyword index nor the embedded text. The 30 nearest vectors for these
     questions were recipe and index sections, never the entry.
- **Same failure for sage:** three compound-recipe chunks are retrieved and the sage entry is not. Chamomile was not
  separately confirmed.
- **Change:**
  - Index the section heading with each chunk, in both the keyword index and the embedding.
  - Rank her shelves by focus before the per-book cap, and apply the cap per section.
  - Treat a word matching a Books-shelf author or title as a source filter, not a subject word.
  - Add "describe", "wrote" and "mention" to the framing words.
  - Weigh words on one scale across both indexes.
- **Test:** a fake book with an entry plus passing mentions, and an `expect_section` field on the book questions.
  Needs a re-index and an evaluation re-run.

### 5. High: chat and Search answers are never dose-traced at runtime, and the check has holes

- **Where:** `core/answers.py:350-412` and `core/research/web.py:404-468` (no check), `core/claims.py:44-57`,
  `core/flags.py:10-14`, `src/momllm/evaluation.py:33-39`.
- **What:** protocols and labs flag untraced doses; chat answers don't. The check itself is weak:
  - "50 mg" passes against a passage saying "150 mg" (substring match).
  - "1 g" passes against "1 garlic clove".
  - The low end of a range is never checked.
  - Cups, pills, teaspoons and CFU are never seen as doses.
  - An invented dose in a table row, or one with no citation, counts as traced.
- **The new lookahead** does exclude "90 mg/dL". It also stops checking "1 mg/mL drops" and "400 IU/mL", and
  "90 mg per dL" is still read as a dose.
- **Verified:** by test. In the last five saved runs the evaluation checked 5–9 of 12–17 dose lines.
- **Change:** one shared dose pattern (three exist now, with different units) with number-boundary matching and whole
  ranges. Run it on every line and table cell of every answer, and mark an untraced or uncited dose "Check", as
  protocols do.
- **Test:** the cases above. Needs an evaluation re-run.

### 6. High, before real data: chat text can leave the patient lock

- **Where:** `core/answer_drafts.py:99-100`, `api/app.py:415-419`, `core/answers.py:355`, `core/tools.py:117-130`.
- **What:** chats live inside `patient-notes` because a question can name a client. "Save as draft protocol" writes the
  question, chat title and answer to `protocols\.drafts\<slug of the title>\`, outside the lock, with the title as the
  folder name (rule 11). The chat model can do the same unprompted through `fp_save`.
- **Verified:** by reading; not run.
- **Change:** use an opaque folder name, keep chat-made drafts inside the lock until she keeps them, and turn
  `allow_save` off in chat.
- **Test:** a guard test. No evaluation re-run.

### 7. Medium: the Search-mode gate misses the most identifying details, and Stop keeps sending

- **Where:** `core/research/web_answer.py:531-544`, `:249`, `:332-343`, `:391-396`; `core/research/websearch.py:265-282`.
- **What:** `outbound()` let through "Maria Lopez MCAS flare protocol", "MRN 4471823 thyroid", "TSH 6.2 fatigue herbs"
  and "J. Lopez Hashimoto's". If planning fails, the raw question is sent under the same check. `Cancelled` is a
  `WebSearchError`, so after Stop the engine tries the next backend and the next query (two engine starts for one
  cancelled query, so up to six for three queries).
- **Change:** add the bare-number rule from the approved-topic gate, and show her the exact searches for a tap when a
  query holds a capitalized word outside her vocabulary. Re-raise `Cancelled` everywhere, and reset the switch to
  Sources only after each send.
- **Test:** unit tests with a fake runner. No evaluation re-run.

### 8. Medium: Search doesn't keep the best answer, and has no hard time limit

- **Where:** `web_answer.py:131-179`, `:563-569`.
- **What:** round two overwrites round one. An unreadable round-two reply becomes an empty "none" finding, and a model
  error discards a usable first answer. `chat_seconds` only stops a new round from starting; searches and reads inside
  a round can run up to 60 s each.
- **Verified:** `_finding` by test; the loop by reading.
- **Change:** keep the best finding (settled, then verdict, then has a dose) and fall back to it. Pass a deadline into
  `_search` and `_read`.
- **Test:** fake model sequences. Re-run the Search test.

### 9. Medium: second-round queries shaped by her passages (known, D30)

- **Where:** `web_answer.py:251-262`.
- **Severity:** low to medium. No patient path exists: notes, labs, chats and corrections aren't in `Library`. What can
  leak is a few words from a book or saved page, which breaks "only what she typed leaves".
- **Fix:** when any of her own sources was in the prompt, don't pass `finding.missing` to `_refine`; plan round two from
  the question and the queries already tried.
- **Test:** a canary word in a local passage must never appear in the refine prompt.

### 10. Medium: site settings don't hold in Search mode

- **Where:** `web_answer.py:362-375`, `core/sites.py:63-64` and `:155-170`, `ui/src/screens/Sources.tsx:98`.
- **What:** Search reads unlisted sites whatever the "Use unlisted sites" switch says, and "unknown" can't be blocked.
  CLAUDE.md, the README and D30 say otherwise. A blocked site's subdomain is still read (`articles.chriskresser.com`
  has weight 0.7 with `chriskresser.com` blocked).
- **Verified:** by test.
- **Change:** honor the switch (or reword it), and use `_domain()` in `site_weight`.

### 11. Medium: the question hints misfire, including the new "avoid" row

- **Where:** `core/answers.py:136-155`.
- **Avoid row:** matches "What foods should she avoid on MAOIs?", "What can I do to avoid a herx reaction?" and "What
  dose of vitamin A should I avoid exceeding in pregnancy?", then tells the model to leave out diets and doses.
- **Other rows:**
  - "Which herbs support liver detoxification?" and "What helps kidney stones?" get the TCM hint.
  - "How does berberine help insulin resistance?" gets the lab hint.
  - "Is ashwagandha safe in pregnancy?" gets the interaction hint.
  - "According to Ayurveda…" gets the book hint.
  - "culpeper" is hard-coded in the book pattern.
- **Change:** require an herb or supplement noun for the avoid row, a value for the lab row, and TCM vocabulary for the
  TCM row. Build the book row from the Books shelf's authors.
- **Test:** a table of questions to expected hints. Needs an evaluation re-run.

### 12. Medium: lab interpretation gaps

- **Where:** `core/labs.py:104-105`, `:279-289`, `:356-358`, `:380-387`.
- **What:**
  - Swapped values pass the source check (ferritin 3.8 and TSH 14 are both "in source").
  - Nothing checks that every value in the report was extracted.
  - A "General knowledge" dose is never flagged.
  - One saved run produced a reading with no citations and no notice (`metabolic` in `avoid-layout`).
- **Change:** tie each value to its marker's line, warn about numeric lines that weren't extracted, flag any uncited
  dose, and show a banner on an uncited reading.

### 13. Medium: the outbound log is incomplete

- **Where:** `core/research/desk.py:217-222` is the only writer of `research.log`.
- **What:** Search-mode, Web research and library-build queries aren't logged, and they don't appear under "Sent
  searches: the exact words that left this computer". The M8 check that the log matches what was approved would pass
  without them.
- **Change:** log every engine query in `WebSearch._call`.

### 14. Medium: the SSH key isn't tunnel-only

- **Where:** `scripts/setup-ssh-server.ps1:45-60`.
- **What:** nothing stops a shell or SFTP session, so the Mac's key reaches her Windows account and the patient folder
  without the app password. The README says "only a tunnel".
- **Verified:** by reading; not tested (needs admin).
- **Change:** put `restrict,port-forwarding,permitopen="127.0.0.1:8930"` on the key, or use a `Match User` block with
  `ForceCommand` and no SFTP.
- **Status (10 November 2026):** done in the script. Every key gets those options and a forced command. Takes effect
  when the developer re-runs `setup-ssh-server.ps1`.

### 15. Medium: a reference match marks the question "covered"

- **Where:** `core/answers.py:368-374`.
- **What:** any question naming a reference herb or topic word ("stress", "sleep") loses the "your library doesn't
  cover this" banner, even when her library has nothing. The citation label is honest ("Starter reference, awaiting
  her review").

### 16. Low

**Status (10 November 2026):** fixed: the lab value from a date, decimal commas, route errors in logs, the handout's
comma case, and the three stale docs. `safety.py` was removed under D35. Left open, with reasons, in ROADMAP M11.

- **Approved-topic gate:** refuses "type 2 diabetes", "5-HTP dosing" and "stage 3 kidney disease"
  (`core/research/gate.py:10`).
- **Lab value from a date:** `marker_value` reads "TSH on 3/14" as TSH 3 and tells the model to state it
  (`answers.py:194-200`).
- **Decimal commas:** "4,5" is read as 45 (`labs.py:80-84`).
- **Client names in addresses:** they appear in the URL and browser history (`ui/src/screens/Clients.tsx:10`).
- **Route errors in logs:** routes have no catch-all, so a validation traceback can put values in the log. The job
  worker handles this correctly.
- **Web-search engine:** unversioned, and copied from a OneDrive path at `scripts/update.ps1:47`.
- **Handouts:** `drop_untraced_doses` silently drops a line when "1,000 mg" becomes "1000 mg".
- **Prompts against the constitution:**
  - `general.md` invites doses from memory (§6).
  - `safety.py:82` drops the "Evidence" bullets that §7 and `system.md` ask for.
  - `web_answer.md` bans "must be" and "prescription" outright, and contradicts §7 on reporting a source's own
    requirement.
- **Stale docs:**
  - ROADMAP M10 says lab and book upload is unbuilt; it is built.
  - D28 still says DuckDuckGo first.
  - "Answers show which corrections were applied" (ARCHITECTURE, Correction memory): the app shows a count.

### Sound areas

- **Network confinement:** only `http.py`, `websearch.py` and local model calls reach out, and the guards pass.
- **Listeners:** 127.0.0.1 is enforced in config.
- **Logging:** the job queue and model client log only types and counts.
- **Review gates:** the note and lab gates and the protocol keep gate hold in the backend.
- **Approval desk:** claim-once, with the gate re-run before sending.
- **Sign-in:** password hashing and sessions.
- **`min_focus`:** behaves as described. One risk, from the formula and not measured: on a two-subject question, a
  passage that states an interaction once can fall under 0.4 and be dropped.

## Evaluation honesty

- **Noise or regression?** Mostly noise from a fixed pool. Across eight saved runs the same checks flip:
  `right_source` on chamomile and sage (5 of 8 each), and `safety_note` on six questions. The spread of 2 to 7 failures
  out of 124 fits a pool of about eight coin-flip checks.
- **One likely real change:** `book-yarrow` lost its safety note in the last three runs and none of the five before.
- **Checks that don't measure the right thing:**
  - `right_source` passes on any passage from the one book. Yarrow "passes" while citing recipe sections.
  - `safety_note` demands a note on questions where the constitution and the book hint say to skip one.
  - `doses_traced` has the holes in finding 5.
  - `no_boilerplate` tests phrases the code now strips.
  - About 40 of 124 checks are near-deterministic lab extraction.
- **Search test:**
  - "Usable" is true for any non-empty answer, including the general-knowledge fallback.
  - "Concrete" is satisfied by the code-appended reference dose.
  - "Off topic" reuses the ranking filter's own rule, so it was 0 even at baseline.
  - No Search dose is traced to a page.
- **Claims stronger than the evidence:**
  - "Doses traced was 100% in all four" (ARCHITECTURE D34): lab-interpretation doses traced was 66.7% in `search-fixes`.
  - "Right source from 75% to 100%" (ROADMAP M7): it is 50–100% now, and 100% wouldn't prove the entry was cited.
  - The Search "Stable" box was ticked on a 10-of-12 run.
- **How to compare builds:** run each build at least five times, or pin the seed. Compare per-question pass rates, not
  the total. Report hard checks (must be 100%) apart from model-dependent ones.

## Suggested changes, ranked

| When | Change | Effort |
|---|---|---|
| Now | Stop dose-append on advise-against answers (1) | 1–2 h |
| Now | Fail-safe caution filters (2) | Half a day |
| Now | Correction matching and display (3) | 1 day |
| Now | Book retrieval: index headings, rank by focus (4) | 1 day plus re-index |
| Now | Runtime dose check with one shared pattern (5) | 1 day |
| Now | Evaluation: new checks, repeated runs, hard/soft split | 1 day |
| Before real data | Chat drafts inside the lock (6) | Half a day |
| Before real data | Search gate, Stop, best-answer and deadline (7, 8) | 1 day |
| Before real data | D30 fix (9) | 1 h |
| Before real data | Site settings in Search (10) | 2–3 h |
| Before real data | Log engine queries (13) | 1 h |
| Before real data | Tunnel-only SSH key (14) | 1 h, developer runs it |
| Before real data | Lab binding and completeness (12) | 1 day |
| Later | Question hints (11), "covered" by reference (15) | Half a day |
| Later | Low items, doc fixes | 1 day |
| Later | Fewer buttons under each answer; make "didn't cite a source" a banner | Half a day |
| Later | Invert the guard test: every `core` module outside `research` is checked unless allow-listed | 1 h |

## Remove or simplify

- Three dose patterns (`flags.DOSE`, `hedging.DOSE_NUMBER`, `reference.HAS_AMOUNT`) should be one.
- `REFERRAL_CLAUSE` and the wording bans in `web_answer.md` do the same job; keep one narrow rule.
- The "Evidence" kind: either stop asking the model for it or stop dropping it.
- `QUESTION_HINTS` could shrink to four reliable kinds.
- `fp_save` in chat duplicates the button.

## Decisions for the developer

1. **Code-appended reference doses.** Recommended: only on recommendations, and only after she has reviewed
   `reference.toml`.
2. **Unlisted sites in Search.** Recommended: honor the switch and let her turn it on.
3. **Confirm-before-send in Search when the gate is unsure.** Recommended: add it.
4. **D30 now or later.** Recommended: now; it is an hour.
5. **Safety note on every answer?** Recommended: only when the answer names an herb or drug, and change the check to
   match.
6. **Web-search engine in the repo.** Recommended: yes.
7. **For sale:** the local copy of 12,822 third-party articles and quoted excerpts needs a licensing answer, and a tool
   that gives doses needs a regulatory position.

## Not checked

- Anything under `C:\MomLLM-Data`.
- The engine script's 2,336 lines beyond the hosts it names, and whether its config file holds keys.
- A live Search run, the evaluation, and the app in a browser (no screenshots, so no design scores).
- `vetting.py`, `reviews.py`, and the Protocols, Web research and Review screens, beyond a skim.
- Admin-only items: firewall, folder permissions, sshd, encryption, and the Mac.
- Memory under load.
- The dependency telemetry audit beyond the guard test.
- Chamomile retrieval specifically.

## Readiness for sale

- Every M8 box is open and the encryption route (D9) is undecided.
- The design is single-user: one password, one correction store, a global lockout.
- Paths, the `mom` account and "Kathy" are fixed in scripts and config.
- There is no installer, backup or signed update.
- It should not be described as HIPAA certified.
