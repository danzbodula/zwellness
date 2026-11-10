# Search and retrieval checklist

Working list for making Search answers and source selection trustworthy. Started 9 November 2026.

## What "good" means

Measured on a fixed set of practitioner questions, on practice data only.

**Search mode**

> **The measures changed on 10 November 2026, and Search has not been re-run since.** The ticks below were earned on the old marks, which REVIEW.md found too easy: "usable" counted a general-knowledge fallback, "off topic" reused the ranking filter's own rule, and no dose was traced to a page. The test now reports **answered** (something came back), **from pages** (the answer stands on pages it cites, with no banner and no general-knowledge part), **doses traced** (the app's own check marked none) and **off topic** (a cited page holds none of the `about` words a person wrote for the question). Treat each tick as unconfirmed until the next run.
- [ ] Re-run Search on the new marks, twice, and re-check every line below.
- [x] No dead ends: every question gets a usable answer, never a verdict of "none". (12 of 12, and 10 of 10 in the second run)
- [x] Concrete: at least 10 of 12 give a dose or specific named treatments. (10 of 12)
- [x] Stable: run twice, at most 2 of 12 change from usable to not usable. (none changed; the second run stopped at 10 of 12, and the last 2 can't break the limit)
- [x] On topic: no cited page is off the question's subject. (titles read by hand; one odd-looking UTI article does state the nattokinase caution it's cited for)
- [x] Time: the slowest answer is under 3 minutes. (144 s in the full run, 147 s in the partial one)

**Retrieval (Sources only)**
- [ ] Off-topic citations: none across the 16 sample questions. (1 left in the 12 Sources-only questions: an intermittent fasting passage cited in "Which herbs should I avoid in pregnancy?". The other 4 are the Search questions above.)
- [x] Nothing lost: a question her library covers still finds its sources. (12 of 12 covered, with sources)

**Overall**
- [ ] The evaluation stays at 98 or above, with doses traced at 100%. (not reliably: four runs gave 96.8, 98.4, 94.4 and 95.2. Doses traced was 100% in all four. The swing is in which answers cite the book and which have a safety note.)
- [x] All tests pass. (467)
- [x] Only what she typed leaves the PC: no change sends more than before. (the deferred second-round item in the roadmap is unchanged)

## Work

- [x] Build a repeatable Search test (`eval\run_search.py`, 12 questions in `eval\search_questions.toml`)
- [x] Record the starting numbers: 12 of 12 usable, 8 of 12 concrete, slowest 177 s, mean 116 s (9 November)
- [x] Find out why Search fails: only the first 5,000 characters of a page were read, later rounds pushed earlier pages out of the prompt, and block pages took reading slots
- [x] Fix page picking: read 30,000 characters and keep the opening plus the best paragraphs; pages with amounts first; block pages skipped
- [x] Add the reference dose for a treatment the answer names without an amount
- [x] Measure how relevant the passages really are: a single mention scored full marks
- [x] Add a minimum relevance filter (`min_focus`), never applied to her books
- [x] Stop when time runs out: a round over the limit used to repeat the same searches
- [x] Re-run Search until its bars are met
- [x] Run the sample questions and the evaluation on this build
- [x] Stop reading a lab range ("90 mg/dL") as a dose, and take "consult your doctor" clauses out of answers
- [x] Give "what to avoid" questions their own layout, instead of the dose table
- [ ] Find out why book citations and safety notes vary, and steady the evaluation
- [x] Update the docs
- [x] Report back with the numbers so far
