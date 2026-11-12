---
name: z-wellness-design
description: Z Wellness's look, Z Studio's hybrid of iOS structure and Claude's visual design with the sage of the Z Wellness leaf as its accent. iOS supplies the structure (grouped lists, sheets, 44 pt targets, the type scale). Claude supplies the surface: warm paper backgrounds, ink text, ink primary buttons, hairlines instead of shadows. Figtree is the UI typeface, with Hanken Grotesk for headings. The leaf's sage is a lively accent on selection, icons and secondary actions, teal means done, and there's no orange. Covers tokens (claude-tokens.css), type, spacing, buttons, controls, motion, an anti-slop checklist and a 1–10 critic rubric (Non-AI-slop, Ease on the eyes, Claude nativity). Load it together with ios-design before designing or reviewing any Z Wellness UI, and give both to every design critic.
---

# Claude design × iOS: the Z Studio hybrid, in Z Wellness sage

Z Wellness keeps **iOS's bones** and wears **Claude's skin**. `ios-design` stays the authority on structure: grouped lists, sheets, nav bars, segmented controls, 44 pt targets, the Dynamic Type sizes, the 8-pt grid and accessibility. This skill replaces iOS's **surface**: color, typefaces, buttons, borders, depth and motion feel. Where the two disagree, this skill wins on looks and `ios-design` wins on structure and accessibility.

Source: [github.com/Yacey/claude-design](https://github.com/Yacey/claude-design) (MIT), a study of claude.ai and anthropic.com's public CSS. The original is in `upstream/`, in Chinese; `upstream/references/palette.md` has the full gray ladder. Anthropic's own fonts (Styrene, Tiempos) are paid and not used. Figtree and Hanken Grotesk stand in.

**Mental model:** a friendly, careful tool on warm, heavy paper. Ink carries the text and the main action, and the leaf's sage brings it to life. Sage marks where you are and what you can act on: the selected row, the icons in a list, secondary and in-content actions, toggles and links. It is not a glossy iPhone app, a SaaS dashboard or a neon tech product, and it isn't a lifeless beige document either.

**Two departures from Claude, both the user's call:**
1. **The accent is the sage of the Z Wellness leaf,** not Claude's clay orange or Z Studio's blue. There's no orange or clay anywhere; amber only ever means "needs attention".
2. **Sage is used generously enough to give the screens life.** An earlier pass rationed it to about 5 marks per screen, and the user found that lifeless. The pure iOS pass went too far the other way, with sage on *everything*: filled primary buttons, nav bars and every label. The balance: the primary button and navigation are ink, and sage carries selection, icons, secondary and in-content actions, links and controls.

## 1. What comes from where
| Aspect | From iOS (`ios-design`) | From Claude (this skill) |
|---|---|---|
| Layout | Inset-grouped cards, rows ≥ 44 pt, sidebar + content, sheets with Cancel / Done, bottom bars on phones | More air around groups (24–32 pt), content ≤ 720 px for prose |
| Color | Semantic token names, light/dark/increased contrast, one accent, status colors meaning one thing each, colored icon tiles in lists | Paper and ink values, muted status colors, **no pure white or black**; the one accent is the leaf's sage; done is teal |
| Type | The Dynamic Type sizes and rem scaling, an 11 pt minimum, hierarchy by size, weight and label color | **Figtree** for the UI and body text, **Hanken Grotesk** for headings, JetBrains Mono for numbers and code, tight tracking on big titles |
| Buttons | Placement: one primary per region, Cancel leading and Done trailing, 44 pt targets; tinted secondary buttons | Look: an **ink** filled primary, sage-tinted secondaries, radius 8, weight 500–600 |
| Depth | Materials on the control layer only | **Hairlines, not shadows.** Floating layers (menus, popovers, toasts) get a hairline plus one soft shadow |
| Motion | What to animate, reduced motion, 150–350 ms | Claude's long-tail ease `cubic-bezier(0.16, 1, 0.3, 1)`; no bounce, pulse or loops |
| Brand | — | The **sage leaf mark stays exactly as it is** (`ui/brand/leaf.svg`), and its sage is the app's accent |

## 2. Color
Use the tokens in `claude-tokens.css` and copy it into the app after `theme.css`. It keeps the iOS token names (`--label`, `--bg-grouped-2`, `--tint`…), so components don't change. Never put a hex value in a component.

| Role | Light (paper) | Dark (ink) |
|---|---|---|
| Page (`--bg-grouped`, `--bg-2`) | `#F0EEE6` ivory-medium | `#1A1918` |
| Desktop window and sidebar (`--sidebar-bg`) | `#E8E6DC` ivory-dark | `#1F1E1D` |
| Card, sheet content (`--bg-grouped-2`) | `#FAF9F5` ivory-light | `#262624` |
| Field (`--bg-field`) | `#FDFCF9` with a `#D1CFC5` border | `#1F1E1D` with a `#4D4C48` border |
| Primary text (`--label`) | `#141413` | `#FAF9F5` |
| Secondary text (`--label-2`) | `#5E5D59` (5.9:1) | `#B0AEA5` |
| Hints, placeholders (`--label-3`) | `#6B6A65` (5.1:1 on cards) | `#9A9890` |
| Hairline (`--separator`) / card edge (`--card-border`) | `#DEDCD1` / `#E8E6DC` | `#3D3D3A` / `#30302E` |
| Sage text and glyphs (`--tint`) | `#4A7340`: the leaf's sage, deepened to pass as text (5.2:1 on cards, 4.7:1 on the page) | `#A3C78F` |
| Sage fills and marks (`--accent`) | `#5F8A52`, the leaf's own sage (toggles, progress, dots; not text; 3.8:1) | `#8FB57C` |
| Soft sage (`--accent-soft`) | `--accent` at 14% over the card (selected rows, icon tiles, tinted buttons) | `--accent` at 18% over the dark card |
| Sage text on soft sage (`--tint-on-soft`) | `#3F6436` (5.5:1): tinted buttons, selected chips and segments | `#B6D6A4` |
| Primary button (`--fill-primary` / `--on-primary`) | ink `#141413` / paper | paper `#FAF9F5` / ink |
| OK / attention / failed | teal `#3F8F7E` / amber `#CC8A3B` / `#B53333` | `#6FBFAE` / `#DDA15E` / `#E07A72` |
| Source categories (`--cat-*`, words in `--cat-*-text`) | holistic = the accent, research `#5B85B8`, conventional `#87867F`, contested `#A0699A` | `#8FB57C`, `#7FA6D6`, `#87867F`, `#C495BC` |
| Review marks | a low-confidence word on `--flag-bg` (amber over the card), `[unclear]` on `--unclear-bg` (red over the card), a lab range as a teal `--lab-band` | the same mixes over the dark card |

**Rules**
- **Paper, never white; ink, never black.** No `#FFF` surfaces and no `#000` text.
- **Ink for the main action and for navigation.** The primary button is ink-filled. Back, Cancel, Close, the nav bar and toolbar icons are ink or ink-gray.
- **Sage gives the screens life.** Use it on:
  - selected rows in the sidebar and step list (a soft sage fill), and selected chips, photos and tabs
  - icons: sidebar icons, and list-row icon tiles (a sage glyph on a soft sage tile)
  - secondary buttons (a soft sage fill with sage text)
  - in-content text actions (Edit, Add, Show, View on Photo, action rows)
  - links, focus rings, toggles that are on, progress bars, checkboxes, and the info icon on banners
- **Where sage never goes:** a filled primary button, body text, decoration with no meaning, and more than one sage *filled* shape per region.
- **No orange or clay accent.** Orange-amber only ever means "needs attention".
- **Status colors** are muted and mean one thing each: teal = done (teal, not olive, so a finished item never reads as a sage selection), amber = needs attention, red = failed or destructive. Always pair them with a word or an icon, and use the `--text-*` variants for words.
- **Depth comes from a change of surface plus a hairline,** not from a shadow. A card is ivory-light on ivory-medium, with a 1 px `--card-border`.

## 3. Typography
- **Figtree** (variable, bundled with `@fontsource-variable/figtree`) is the bulk: all UI text, body, rows, buttons, fields and section headers. It's round and inviting.
- **Hanken Grotesk** (bundled, `--font-display`) is the sharper face. Use it only for headings: the large title, titles 1–3, big group titles, sheet and nav-bar titles, and the brand name.
- **JetBrains Mono** (bundled) is for numbers in tables and code, with `font-variant-numeric: tabular-nums`.
- Don't add a serif or a third display face: this is a tool, not an essay.
- **Sizes:** the iOS Dynamic Type scale in `rem` (body 17, subhead 15, footnote 13, the 11 minimum), unchanged.
- **Weights:** 400 for body, 500 for buttons and section headers, 600 for row titles and headlines, 700 for the large title only.
- **Tracking:** −0.02em on the large title and title 1, −0.01em on titles 2–3 and the headline, 0 on body text.
- **Section headers:** footnote size, weight 500, `--label-2`, sentence case. No ALL-CAPS eyebrows in the app chrome.
- **Copy:** plain verbs and sentence case. Use an em dash rather than a parenthesis where it reads better. No "unlock", "seamless", "supercharge" or "revolutionize".

## 4. Spacing and layout
- **The 8-pt grid:** 4, 8, 12, 16, 20, 24 and 32, as in iOS. Claude leans generous:
  - 24–32 pt between groups.
  - 16 pt inside cards.
  - 12 pt between bezeled controls.
  - 20 pt side margins on wide screens.
- **Align to one inset:** in a card, every row's text, the hairline separators and the section header above the card all start at the same 16 pt inset. In icon rows, separators start at the text.
- **Don't box everything.** A group is one card. Don't put cards inside cards, or a border around something that's already on a card.
- **Prose** (intros, notes, briefs) is at most ~720 px wide. Tables and the 3D viewer can be wider.

## 5. Buttons
| Kind | Look | Use |
|---|---|---|
| **Primary** (`.btn-filled`) | Ink fill, paper text, radius 8, weight 600, 44 pt tall (36 small) | The one main action in a region: Rebuild, Next, Save and Rebuild |
| **Secondary** (`.btn-tinted`) | A soft sage fill (`--accent-soft`) with sage text (`--tint`); hover deepens the fill | Supporting actions next to the primary: Add Measurement, Rewrite the Brief |
| **Gray** (`.btn-gray`) | A `--fill-3` warm fill, ink text | Quiet row actions (Rebuild, Open in QIDI on a size row), Back in a footer |
| **Text** (`.btn-plain`) | Sage text, weight 500, no fill; hover is `--fill-4`. Ink in sheet heads and the nav bar | In-content actions: Edit, Add, Show, Side by Side With Photos |
| **Sheet confirm** (`.sheet-head .btn-plain.strong`) | A small ink-filled button, 32 pt tall, radius 8 | Done, Save or Add in a sheet's trailing slot |
| **Destructive** | `--destructive` text; filled only inside a confirmation | Delete…, always confirmed |
| **Icon** (`.icon-btn`) | A `--label-2` glyph, round hover fill, 44 pt target; pressed is sage on soft sage | Toolbars, row trailing actions |
| **Link** (`a` in text) | Sage (`--tint`) text, underlined on hover | Links inside sentences |

There's one filled button per region, there are no gradients, and labels are plain verbs.

## 6. Surfaces and controls
- **Cards:** `--bg-grouped-2`, radius 10, a 1 px `--card-border` ring, no shadow, with hairline row separators inset to the text.
- **List-row icons** (`.row-icon`): a sage glyph on a soft sage tile, radius 6. The History timeline keeps plain gray glyphs.
- **Fields** (input, select, text area): `--bg-field`, a 1 px `--field-border`, radius 8. Focus is a 2 px sage outline. Units are a trailing `--label-2` suffix. On phones, label-leading / value-trailing rows (Value1) show the value as borderless text.
- **Segmented control:** a `--fill-3` track, radius 8. The selected segment is a paper thumb with a hairline ring, not a drop shadow.
- **Toggle:** iOS geometry, `--accent` sage when on, with a paper knob.
- **Checkbox and radio:** native, with `accent-color: var(--tint)`.
- **Chips:** radius 6, a `--fill-3` fill and sage text. Selected chips get a soft sage fill and a sage ring with a check.
- **Sidebar and step list:** sage icons. The selected row is a soft sage fill (`--accent-soft`) with ink text in weight 600. New Part is sage.
- **Nav bar and sheet heads:** a warm translucent bar (`--material-bar`) with a hairline under it. Titles are in Hanken Grotesk. The sheet's corners have radius 12.
- **Floating layers** (menus, popovers, toasts): `--bg-grouped-2`, a hairline ring and a single soft shadow (`0 8px 24px rgb(20 20 19 / 0.10)`). These are the only shadows in the app.
- **Empty states:** an icon in `--tint` or `--label-3`, one line in title 3, one sentence of `--label-2`, and one primary ink button.
- **The chat and its history (as Claude does it):**
  - **A fresh chat:** opening the app after a while (an hour with nothing said) starts a new chat. The page holds only the greeting, its few lines of news and the composer, centered with air around them. No old messages, no "earlier" link in the page.
  - **Recents:** past chats sit in a "Recents" list. On a desktop it's a sidebar section under the navigation: one line per chat, its title only (no date, no preview, no icon), truncated with an ellipsis, in `--label`, the open chat on the soft sage selection fill. On a phone, a sidebar button at the navbar's leading edge opens the same list in a drawer or sheet; a new-chat button (a plus, as Claude's) is at the trailing edge; on a desktop the plus sits at the end of the Claude row at the top of the sidebar.
  - **Titles:** Claude names a chat from its first message: three to six words, sentence case, no quotes or period ("Queue the nose test print"). Never "New chat" or a timestamp once something has been said.
  - **All chats:** a "Show all" row at the foot of Recents opens the full list, with a search field, a title per row and a quiet `--label-2` "2 hours ago".
  - **Opening one** shows its whole conversation and you carry on in it. Each row's trailing "…" (on hover on a desktop, or a long press on a phone) offers Rename and Delete, and Delete asks first.

## 7. Motion
- **What moves:** follow `ios-design` §6, with motion only to explain a change.
- **Curve:** `cubic-bezier(0.16, 1, 0.3, 1)` (Claude's expo-out). Small changes take 150–200 ms, and sheets and expansions take 250–350 ms.
- **Banned:** bounce, elastic, pulsing, blinking, infinite loops, and scaling beyond 0.95–1.05.
- **The one loop: the working leaf.** While Z Wellness works, the leaf mark grows and draws back and a green light runs through the words of the stage it is on (`ui/src/ui/Musing.tsx`). The developer asked for the animation on 11 November 2026, and on 12 November replaced the playful "musing" words with real stages: a practitioner should never have to wonder what a word means. A chat answer lists the stages it has finished, ticked, with the current one under them, as Claude shows its thinking. Every stage is reported by the backend when it starts it (`core\progress.py`); none is shown on a timer or invented. Reduced motion holds a still leaf. A chat still thinking shows a breathing dot in Recents. Nothing else loops.
- **Reduced motion:** replace movement with a fade.

## 8. Anti-slop checklist (the hybrid)
The iOS list (`ios-design` §8) still applies. Add the hybrid's own tells:
- **Lifeless beige:** paper on paper with gray icons, gray selection and ink everything, so nothing tells you where you are or what to tap. The sage is there to prevent that.
- **Sage as paint:** filled sage primary buttons, sage body text, sage section headers, or sage decoration with no meaning.
- **Any orange or clay accent:** it reads as a Claude knock-off, and orange already means "needs attention".
- **Fake Claude:** a sparkle or star "Claude" mark, a serif hero headline on a tool screen, giant display type, or ALL-CAPS eyebrows on every section.
- **Mixed systems:** iOS cool grays (`#F2F2F7`, `#E8E8ED`, `#1C1C1E`) left beside paper, or shadows on cards.
- **Off-brand fonts:** Roboto, Open Sans, Lato or a script face. Hanken Grotesk is for headings only, never body text.

## 9. Scoring rubric for design critics (1–10)
This is the same scale and gate as `ios-design` §9, with **Claude nativity** in place of iOS nativity. Score each criterion on its own, citing specific screens and elements with screenshots, then give the overall score.

| Score | Non-AI-slop | Ease on the eyes | Claude nativity |
|---|---|---|---|
| 10 | Indistinguishable from a first-party Anthropic product; every element earns its place | Calm yet alive in light and dark, perfect contrast, generous rhythm, nothing glaring | Reads instantly as Claude-made: paper and ink, hairlines, Figtree with Hanken headings, an ink primary, the leaf's sage giving selection, icons and actions their life, and iOS structure underneath |
| 9 (shippable) | No slop tells; one or two trivial nits | Comfortable for hours of use, both modes | One or two minor deviations a designer would notice |
| 7–8 | One slop tell or a noticeably generic screen | Mostly comfortable; one harsh spot (contrast, density, glare, or lifeless monotony) | Recognizably Claude-inspired, but with sage as paint (filled sage primaries, sage everything), lifeless beige, glossy components, shadows, an orange accent, or a mismatched palette |
| 5–6 | Several tells | Fatiguing in one mode, cramped or noisy | A generic warm-toned web app |
| ≤4 | Template or dashboard slop | Hard to read | Not Claude at all |

**Gate:** the overall score is the **minimum** of the three, not the average. A critic still checks the `ios-design` structure rules (targets, grouping, sheets, contrast) and reports breaks under Ease on the eyes or Non-AI-slop.

## Files
- `claude-tokens.css` — the hybrid token layer. Copy it to `ui/src/styles/claude-tokens.css` and import it after `theme.css`.
- `upstream/` — the original claude-design skill (MIT, commit in `upstream/COMMIT`): palette, typography, motion and patterns, for reference.
