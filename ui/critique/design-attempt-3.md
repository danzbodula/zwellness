# Critic 2 (design quality), attempt 3 (the last)

Fresh subagent with the `ios-design` and `z-wellness-design` skills, given attempt 2's issue list and the points kept on purpose.

**Scores:** non-AI-slop 8, ease on the eyes 8, Claude nativity 9. **Overall: 8.** Attempt 2's issues: 9 of 11 fixed, 2 partly. The loop allows three attempts, so Critic 2 stops here.

| Attempt | Non-AI-slop | Ease on the eyes | Claude nativity | Overall |
|---|---|---|---|---|
| 1 | 8 | 7 | 8 | 7 |
| 2 | 8 | 7 | 8 | 7 |
| 3 | 8 | 8 | 9 | 8 |

## Fixed after attempt 3 (no further scoring, per the loop)

| Finding | Change |
|---|---|
| Citations were two components: plain "[1]" in chat and labs, chips in the article | One mark everywhere. Chat answers, lab readings and their safety notes now show the article's sage marks, and tapping one brings its source into view and marks it |
| Citation marks 27×26 px | Drawn at 30 pt, with a padded 44 pt hit area |
| Disabled primaries were gray slabs | The ink button at reduced strength |
| "Check:" lines about 4.3:1 on their wash; the glyph centered on two lines | A lighter wash, body-size text, the mark at the first line |
| Source tags under the title in chat and labs, trailing in the article; no icon on "Peer-reviewed" | Attempt 2's fix had been overridden by an earlier rule further down the stylesheet. Tags now trail on wide windows everywhere and every kind has a mark: a book for hers, a leaf for holistic, a flask for research, a warning for contested, a stethoscope for conventional |
| "Blocked" in red | Neutral: a block is her setting, not a failure |
| Mono outside tables (zoom level, source numbers) | The body face with even figures |
| Home suggestion chips 36 px | 44 pt |
| The chat answer boxed in a bordered card | Open prose on the page, as Claude sets replies; the safety note keeps its rule |
| The article's sticky bar a column-width band with buttons flush | Insets its buttons |
| The phone sheet head lopsided | Even margins either side |
| No tab marked on Settings on a phone | Library's tab stays marked, since Settings is reached from Library there |

A section label added in round 1 for sources without a page was reverted: for an EPUB, the label is the first heading in that part of the book, which named the wrong herb for Culpeper's camomile entry ("BURNET"). No label is better than a wrong one.

## Declined, with reasons

- **Note and lab detail are wider than their lists.** The note review sets the scan and its transcription side by side, and lab values are a table with range bars; both need the width. The article and lists keep the narrower prose column.
- **A chevron that expands in place (Sources groups, Books shelves).** It turns from › to ⌄ as it opens, as iOS's own disclosure groups do.
- **The two lab ranges in different type.** The lab's range is part of the values table in mono, as the skill asks for numbers in tables; her optimal range is a note under the bar.
- **"Light or dark" wraps beside the control on a phone.** A two-word label next to a three-part control; it stays readable.
