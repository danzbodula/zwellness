# Critic 2 (design quality), attempt 1

Fresh subagent with the `ios-design` and `z-wellness-design` skills, scoring with §9 of `z-wellness-design`. It captured every screen at 1440 and 390, in light and dark, plus increased contrast and reduced motion. It changed no data.

**Scores:** non-AI-slop 8, ease on the eyes 7, Claude nativity 8. **Overall: 7.**

## What it found, and what changed

| Finding | Change |
|---|---|
| Settings at 390: "Mode" ran into its value | A value row's value takes up to 60% and wraps on its own side |
| The source bar's lime and bright blue matched no token | The bar now uses the app's own category hues (deep sage-teal for her books, the leaf's sage, its blue, plum, a warm neutral), stepped just enough to pass the dataviz validator's color-blind and normal-vision separation in both modes. The neutral for "conventional" is a deliberate trade, covered by the printed shares, gaps, legend and table view. |
| Citation marks about 18×20 px | 28 × 28 pt, with a 44 pt hit area |
| Phone sheets were centered cards; Chats had Done leading | Sheets rise from the bottom with a grabber on phones; Chats has New chat leading and Done trailing |
| Home placeholder wrapped and was cut off at 390 | "Ask about an herb or a pattern…" |
| Note review: zoom tools stacked; no header over the text; white scan glare in dark | Tools in one row at 44 pt; "What the note says" over the text; the scan is dimmed slightly in dark mode |
| Compact rows squeezed titles at 390 | In rows that open something, the status moves under the title |
| Corrections: inline Edit and Forget… | One "…" menu, as chats have |
| "At a glance" had a sage stripe bending round the corner | A plain card |
| Lab optimal band near-invisible in dark; the reading card wider than its text | A stronger band in dark mode; the reading keeps to 800 px |
| "General knowledge" rendered three ways; a rule inside the safety note's rule; sources laid out differently | Bracketed labels are tidied in code (answers and labs); no second rule inside the safety note; every sources list uses one grid |
| Two "Check the scanner" buttons; "Sign out" row with a "Sign out" button; a column of red "Block" | One button; "Signed in on this browser" with Sign out; Block is a plain action, since it's undone with one tap |
| A sidebar glyph overlapping the leaf on the home page | The home page's phone bar no longer shows on wide windows |
| Disabled filled buttons looked dead | `--fill-3` with `--label-3` text |

Also found from its log: three server errors when the labs list was opened while a lab was being added. The folder exists before its record does, for about 15 seconds while the model reads the values. The list now skips a lab still being read. A test pins it.

## Declined, with reasons

- **"Low" in red while "Above optimal" is amber.** The developer approved this palette on 7 November: red means out of the lab's own range, amber in range but not optimal, teal optimal. Out of range is the stronger signal, and both always carry their word.
- **The article's sticky action bar on a phone needs a material and a hairline.** It already has both (`--material-bar` at 88% and a separator). The faint text under it is the translucent material doing what iOS's does.
- **Seven blocked outside requests.** Six were the third UX critic's clicks on a source link, which it reported; the driver's log keeps everything since it started. Nothing in the page prefetches links.
