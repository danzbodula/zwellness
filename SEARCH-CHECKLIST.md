# Search and retrieval checklist

Working list for making Search answers and source selection trustworthy. Started 9 November 2026.

## What "good" means

Measured on a fixed set of practitioner questions, on practice data only.

**Search mode**

> **The measures changed on 10 November 2026.** The test now reports **answered** (something came back), **from pages** (the answer stands on pages it cites, with no banner and no general-knowledge part), **doses traced** (the app's own check marked none) and **off topic** (a cited page holds none of the `about` words a person wrote for the question). Search was re-run on them twice on 11 November 2026 (`new-marks-1`, `new-marks-2`); the lines below carry those numbers.
- [x] Re-run Search on the new marks, twice, and re-check every line below. (11 November 2026)
- [x] No dead ends: every question gets an answer that stands on pages it cites. (12 of 12 answered in both runs; from pages 11 of 12, then 12 of 12. `black-seed-allergies` was "not settled" in the first run.)
- [x] Concrete: at least 10 of 12 give a dose or specific named treatments. (12 of 12 in both runs, each with a dose)
- [x] Stable: run twice, at most 2 of 12 change from answered-from-pages to not. (1 changed)
- [x] On topic: no cited page is off the question's subject. (0 off-topic citations in both runs, by the `about` words)
- [x] Time: the slowest answer is under 3 minutes. (156 s and 141 s; mean 90 s and 94 s)
- [ ] Doses traced: every dose in a Search answer is in a page it cites. (**Not met: 8 of 12, then 7 of 12.** The app marks the others "Check", which is the check doing its job. `black-seed-allergies`, `ssri-withdrawal` and `mold-binders` had a dose to check in both runs; `vitamin-d-dose`, `mcas` and `perimenopause-insomnia` in one. Whether each is an invented dose, an uncited line or a wording the check misses has not been looked at; the answers haven't been read.)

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
