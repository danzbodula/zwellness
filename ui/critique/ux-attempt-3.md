# Critic 1 (usefulness and intuitiveness), attempt 3 (the last)

Fresh subagent, as a holistic nurse on first use, on the practice copy, given attempt 2's issue list. Same test driver as attempt 2: every request leaving 127.0.0.1 refused, and the two backend routes that reach the internet refused. It never pressed Send. Its only blocked requests were clicks on a source link to an outside site.

**Scores:** usefulness 6, intuitiveness 8. **Overall: 6.** The loop allows three attempts, so Critic 1 stops here.

It finished all six tasks without help. It called the note and lab checking flows excellent and the protocol "much easier to take in now". What held the score down is content: what a 4B-to-9B model writes from the shelves.

## Evidence by task

| Task | Done | Clicks | What it found |
|---|---|---|---|
| 1. Chamomile question and a follow-up | Yes | ~5 | Sources were podcasts and blogs, not her book. Actions incomplete; the "energetics" paragraph was really about steeping. A "General knowledge" line said "cooling". The safety note named the ragweed allergy, but the follow-up's tincture for an infant didn't mention alcohol. "Something's wrong" sat under the question box. |
| 2. Scanned note | Yes | ~9 | "Show the next one" works for each `[unclear]`. A flagged dose highlights in the text, not on the scan. "Client:" misread as "Client." unflagged. The summary flagged sertraline with ashwagandha. The new client field works; older notes can't be given one. |
| 3. Labs for J.T. | Yes | ~8 | Bars right: TSH and insulin "Above optimal" in amber. "Your optimal range" not explained. One herb only. "[General knowledge:]" inside citation brackets. One article listed twice. |
| 4. Insulin resistance draft | Yes, stopped at searches | ~7 | Much easier to read. But "Nothing is flagged" gave false confidence: branded products, a metformin aside, berberine missing, an optimal fasting insulin of 1–5 against Labs' 2–6, off-topic sources. "Keep in library" greyed with no reason after disputing. |
| 5. Berberine correction | Yes | ~10 | Tried chat first, which can't save a correction. The near-copy warning worked, but its link closed the sheet and lost the text. The edit's "Saved" notice was in the page but not seen on screen. |
| 6. Lean and block | Yes | ~5 | Saved notices seen for both. At full holistic lean, contested sites are still used and conventional ones dropped. |

Extra: asked "What does my Complete Herbal book say about camomile?", the answer came entirely from her book, but with no page numbers, and the label read "Her reference book".

## Fixed after attempt 3 (no further UX scoring, per the loop)

| Finding | Fix |
|---|---|
| Her book missed for "chamomile" | The library's own first cut ranked by framing words, so research abstracts holding "herbal" and "actions" pushed Culpeper's camomile entry out before her books could come first. Her books now come first within the subject inside that cut too. A test pins it. |
| "[General knowledge:]" in brackets | Moved to the front of an uncited line, dropped from a cited one, in answers and labs. |
| Branded products | The system and section prompts name herbs and nutrients, never brands or a shop's products. |
| Alcohol and pregnancy cautions | The system prompt says to mention alcohol for any tincture for a child, an infant or in pregnancy and give an alcohol-free form, and to caution in pregnancy for herbs that bring on menstruation. |
| "Nothing is flagged" | Now says exactly what the checker confirms (a source for every point, every dose in its source) and that relevance is hers to judge. |
| "Keep in library" greyed | A note says why: rewrite it first. |
| Near-copy link lost the text | Now "Use this wording for that one instead", which updates the existing correction. |
| Edit notice not seen | Notices stay 5 seconds, and the edited row says "Updated just now". |
| "Something's wrong" under the box | The chat scrolls the last answer's buttons clear of the question box. |
| One lab source listed twice | One row with both numbers, as in chat. Lab flags read in plain words. |
| "Her reference book" | Shown as "Your reference book". Sources without a page show their section. |
| "Your optimal range" unexplained | A note under the values says they're starter values, not from her books. |

## Remaining gaps, reported honestly

- **Content quality is the ceiling.** Answers and protocols are written by Gemma 4 E4B and Qwen3.5 9B from what's on the shelves. With one book (Culpeper) and the site articles, actions and energetics can be thin or off, and some sources are off-topic. Her own books are still the biggest single improvement.
- **Not built:** saving a correction from chat; a client page tying a client's notes and labs together (and so a sertraline check across them); viewing the cited passage inside the app; PDF upload for labs from the Mac; editing her functional ranges in the app (today it's a config file).
- **Unflagged misreads** like "Client:" read as "Client." Punctuation isn't checked by the two-reader comparison.
- **Contested sites at full lean** are used until she blocks them, by design; the page explains it. Whether that's right is her call.
- **Duplicate sources** that are the same article on two sites (Kresser Institute and Chris Kresser) aren't merged.
