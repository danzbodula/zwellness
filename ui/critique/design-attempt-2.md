# Critic 2 (design quality), attempt 2

Fresh subagent with the `ios-design` and `z-wellness-design` skills, given attempt 1's issue list and the two points kept on purpose.

**Scores:** non-AI-slop 8, ease on the eyes 7, Claude nativity 8. **Overall: 7.** Attempt 1's issues: 9 of 13 fixed, the rest partly. The two broken phone layouts decided the score.

## What it found, and what changed

| Finding | Change |
|---|---|
| Library rows wrapped at 390, counts and chevrons on a second line | Round 1's value-row rule gave every value 60% of the row. A value now takes only its width, up to 60%, and only rows that show a status move it under the title |
| Sources at 390: the "Contested" tag drawn over names and addresses | On phones a source row's tag, status and action move under its name |
| Red for "needs checking" | Amber, on the Protocols row and the article's banner; the banner's action lines up with its text |
| The sheet's dimming skipped the sidebar | Sheets render at the root of the page, so the dimming covers the whole window |
| Searches placeholder cut off; disabled filled buttons dead gray slabs | "A topic, like “berberine”"; a disabled filled button is the same ink button, faded |
| Source rows differed between chat, labs and the article; no icon on her book's tag; "General knowledge" plain text in labs; "Her" against "Your"; no icon tiles in Settings | One layout (number, title, tag) everywhere; a book mark on her book's tag; the tag wherever "General knowledge:" appears in a line; "Your reference book" everywhere; Settings rows get Library's icon tiles |
| Lab detail at 390: unit apart from its value; faint optimal band in light | Value and unit side by side, the lab range under them; a stronger band |
| Note review headers out of line | Both column headers 44 pt tall, at the same inset as the group titles |
| Main button placement varied | Always trailing the title on wide windows |
| Mono outside tables; menu same color as the card in dark; table columns shifting; open chat unmarked in the Chats sheet; Recents rows and section chips under 44 pt; citation marks 26 px | All fixed |
| Settings at 390 a dead end | A "‹ Library" link on phones, where Settings is reached from Library |

**Set aside:** separators in text-only lists already start at the 16 pt inset (`--sep-inset`), the same as icon lists start at their text.
