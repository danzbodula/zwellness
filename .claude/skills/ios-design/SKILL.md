---
name: ios-design
description: Apple iOS Human Interface Guidelines for web and desktop UIs that should look and feel like a native iOS/iPadOS app. Covers system colors (light, dark, increased contrast), the Dynamic Type scale, 44 pt touch targets, grouped lists, nav bars, sheets, Liquid Glass materials, motion, and an anti-AI-slop checklist with a 1–10 scoring rubric. Load it before designing or reviewing any app UI in this project, and give it to any design-critic subagent.
---

# iOS design (HIG) for this project

Source: Apple Human Interface Guidelines, fetched 2026-10-12. Pages used: [Designing for iOS](https://developer.apple.com/design/human-interface-guidelines/designing-for-ios), [Color](https://developer.apple.com/design/human-interface-guidelines/color), [Typography](https://developer.apple.com/design/human-interface-guidelines/typography), [Layout](https://developer.apple.com/design/human-interface-guidelines/layout), and [Accessibility](https://developer.apple.com/design/human-interface-guidelines/accessibility). Values marked † come from UIKit's published defaults rather than the HIG page itself. Apple says system color values may change between releases, so use the tokens in `ios-tokens.css` and never scatter hex values through components.

On the web, 1 pt = 1 CSS px.

## 1. The iOS mindset (from "Designing for iOS")
- **Content first, few controls.** Limit on-screen controls so people can focus on the primary task. Keep secondary details and actions one tap away (menus, disclosure, sheets), not on screen all the time.
- **Adapt.** Support light and dark appearance, larger text, and both narrow and wide windows. Base layout on available width (compact vs. regular), not on device type.
- **Reachability.** Put the primary actions where a thumb or mouse lands naturally: in the bottom toolbar, at the trailing end of the nav bar, or as a full-width button at the bottom of a form. Support swipe actions on list rows where it helps.
- **Use platform capabilities instead of typing.** Use drag and drop, the file picker, the camera, and paste-an-image rather than making people type paths or re-enter data the app could read.

## 2. Color
Use the semantic tokens; never pick raw colors per component.

**System colors.** These are the iOS 26 values from the HIG Color page, as RGB:

| Token | Light | Dark | Light, inc. contrast | Dark, inc. contrast |
|---|---|---|---|---|
| red | 255,56,60 | 255,66,69 | 233,21,45 | 255,97,101 |
| orange | 255,141,40 | 255,146,48 | 197,83,0 | 255,160,86 |
| yellow | 255,204,0 | 255,214,0 | 161,106,0 | 254,223,67 |
| green | 52,199,89 | 48,209,88 | 0,137,50 | 74,217,104 |
| mint | 0,200,179 | 0,218,195 | 0,133,117 | 84,223,203 |
| teal | 0,195,208 | 0,210,224 | 0,129,152 | 59,221,236 |
| cyan | 0,192,232 | 60,211,254 | 0,126,174 | 109,217,255 |
| blue | 0,136,255 | 0,145,255 | 30,110,244 | 92,184,255 |
| indigo | 97,85,245 | 109,124,255 | 86,74,222 | 167,170,255 |
| purple | 203,48,224 | 219,52,242 | 176,47,194 | 234,141,255 |
| pink | 255,45,85 | 255,55,95 | 231,18,77 | 255,138,196 |
| brown | 172,127,94 | 183,138,102 | 149,109,81 | 219,166,121 |

**Grays** (light / dark): gray 142,142,147 / 142,142,147 · gray2 174,174,178 / 99,99,102 · gray3 199,199,204 / 72,72,74 · gray4 209,209,214 / 58,58,60 · gray5 229,229,234 / 44,44,46 · gray6 242,242,247 / 28,28,30.

**Semantic roles.** Exact values are in `ios-tokens.css`.
- **Backgrounds:** use `systemBackground` → `secondary` → `tertiary` for plain screens. Use `systemGroupedBackground` → `secondaryGrouped` → `tertiaryGrouped` for settings-style grouped lists, where the page is gray and the cards are white in light mode. Each level means "a group inside the previous level".
- **Labels:** `label` is for primary text, `secondaryLabel` for supporting text, `tertiaryLabel` for disabled or hint text, `quaternaryLabel` for watermarks, and `placeholderText` for input placeholders. Never use `separator` as text, or `secondaryLabel` as a background.
- **Separators:** `separator` is a hairline that lets content show through; `opaqueSeparator` is solid.
- **Fills:** `systemFill` through `quaternaryFill` are translucent grays for control backgrounds, such as text fields, segmented control tracks and slider tracks.

**Rules**
- **One tint color for the whole app.** Use system blue unless there's a brand reason not to. The tint marks what can be tapped: links, nav bar buttons, the selected tab, toggles. Don't also use it for decoration.
- **Status colors mean one thing each.** green = done/OK, orange = needs attention, red = failed/destructive, yellow = in progress/warning. Never use the same color for two meanings.
- **Never rely on color alone.** Pair status color with a text label or symbol.
- **Primary actions get color on the background,** as a filled button with white text. Only one filled button per screen region. Don't color the backgrounds of several controls side by side.
- **Ship light and dark.** Every custom color needs a dark variant and an increased-contrast variant (`@media (prefers-contrast: more)`).

## 3. Typography
Use the system font stack: `-apple-system, BlinkMacSystemFont, "SF Pro Text", "SF Pro Display", "Segoe UI Variable", "Segoe UI", system-ui, sans-serif`. On Windows this falls back to Segoe UI, which is the correct native equivalent. Don't load a decorative web font. For numbers and code, use `ui-monospace, "SF Mono", "Cascadia Mono", Consolas, monospace`, and add `font-variant-numeric: tabular-nums` for columns of dimensions.

**Dynamic Type, default (Large) size:**

| Style | Weight | Size / leading (pt) |
|---|---|---|
| Large Title | Regular (Bold when emphasized) | 34 / 41 |
| Title 1 | Regular | 28 / 34 |
| Title 2 | Regular | 22 / 28 |
| Title 3 | Regular | 20 / 25 |
| Headline | Semibold | 17 / 22 |
| Body | Regular | 17 / 22 |
| Callout | Regular | 16 / 21 |
| Subheadline | Regular | 15 / 20 |
| Footnote | Regular | 13 / 18 |
| Caption 1 | Regular | 12 / 16 |
| Caption 2 | Regular | 11 / 13 |

- **Sizes:** default body is 17 pt and the minimum is 11 pt. Nothing in the app may be smaller than 11 px.
- **Weights:** use Regular, Medium, Semibold or Bold. Never Ultralight, Thin or Light.
- **Hierarchy:** build it with size, weight and label color (`label` / `secondaryLabel`), not with extra fonts, all-caps headings everywhere, or colored text.
- **Section headers:** grouped-list headers are Footnote in `secondaryLabel`, in sentence case. Large Title appears once per top-level screen and collapses to a 17 pt Semibold inline title on scroll.
- **Scaling:** use `rem` for type, so the app respects the browser's text-size setting, and make sure layouts survive 200% text without clipping.

## 4. Layout, spacing and touch
- **Hit targets:** 44 × 44 pt by default, never below 28 × 28. This applies to mouse UIs too, since the targets make the app calm and easy to use.
- **Spacing between controls:** about 12 pt around bezeled controls, and about 24 pt around borderless ones.
- **Margins and grid:** 16 pt standard side margins on narrow widths, 20 pt or more on wide. Use an 8-pt spacing grid: 4, 8, 12, 16, 20, 24, 32.
- **Corner radii:** 10 pt for inset-grouped cards and 12 pt for buttons. Sheets use 12–16 pt on the top corners. Use continuous-looking corners and never mix more than 3 radii.
- **Reading order:** put the most important content at the top leading corner. Alignment says "related", and indentation says "subordinate".
- **Grouping:** use space and inset-grouped cards. Avoid boxes inside boxes inside boxes.
- **Progressive disclosure:** use disclosure chevrons, menus and sheets instead of showing every option at once.
- **Adapting to width:**
  - *Compact* (< ~700 px): single column with a bottom tab bar or toolbar.
  - *Regular*: sidebar + content (+ inspector), like iPad split view.
  - Keep functionality the same across widths; only the amount shown changes.

## 5. Native components (and how to fake them well on the web)
| iOS component | Use for | Web recipe |
|---|---|---|
| Navigation bar | Title + back + ≤2 trailing actions | Sticky, translucent material (`backdrop-filter: saturate(180%) blur(20px)` over a 70–80% opaque background), hairline bottom separator that appears only when content scrolls under it. Large title below, collapsing on scroll. |
| Sidebar (iPad) | Top-level sections, project list | `secondarySystemBackground`, rows 44 px with an SF-style symbol + label; selected row = tint-colored rounded fill with white text. |
| Inset grouped list | Settings, forms, specs, part properties | Grouped background page; white (dark: `#1C1C1E`) cards, radius 10, rows ≥44 px, hairline separators inset to the text start, chevron `›` in `tertiaryLabel` for drill-down, value text in `secondaryLabel` on the trailing side. |
| Segmented control | 2–5 mutually exclusive views or filters | `tertiarySystemFill` track, white raised thumb with a soft shadow, 32 px tall, 13 pt medium labels. |
| Toggle | On/off settings | 51 × 31 px track, green when on (iOS default) or the tint color. |
| Stepper / text field | Numeric dimensions | Text field with a `tertiarySystemFill` background, radius 10, 17 pt; units as a trailing `secondaryLabel` suffix ("mm"). |
| Sheet | Focused sub-task (new part, log a measurement) | Slides up from the bottom (centered modal card on wide screens), grabber, Cancel (leading) and Done/Add (trailing, semibold). Dims the page behind it 20–40%. |
| Action sheet / menu | Choosing among actions; destructive confirmation | Context menu or bottom sheet. The destructive item is red and sits last; confirm destructive actions. |
| Toolbar / tab bar | Primary actions on compact widths | Bottom-anchored, translucent material, icons + short labels, ≤5 items. |
| Empty state | Nothing here yet | A single SF-style symbol in `tertiaryLabel`, a Title 3 line, one sentence of Body text in `secondaryLabel`, and one primary button. No illustrations of robots or sparkles. |
| Progress | Long tasks | Thin linear bar or the system spinner, with a text label of what's happening. |

For icons, use SF Symbols-style line icons (e.g. Lucide or Phosphor "regular" weight, 1.5–2 px stroke, matching text weight). Keep one icon family, and no emoji in the UI chrome.

**Liquid Glass / materials (iOS 26).** Controls float above content on translucent glass, and content scrolls underneath. Apply glass only to the control layer (nav bar, toolbars, tab bar, floating buttons), never to content cards. Glass has no color of its own; tint it only for the single primary action. Keep text on glass legible at rest. Respect `prefers-reduced-transparency` by falling back to an opaque background.

## 6. Motion
- **What to animate:** use motion to explain a change, such as a sheet sliding up, a row expanding, or a push-style navigation. Never animate for decoration.
- **Timing:** springy ease-out, about 250–350 ms (`cubic-bezier(0.32, 0.72, 0, 1)` is a good iOS-like curve). Small state changes take 150–200 ms.
- **`prefers-reduced-motion`:** swap slides, zooms and depth changes for fades. Remove bounce, and don't animate into or out of blur.
- **Banned:** no blinking, no pulsing glows, no auto-playing loops.

## 7. Accessibility (non-negotiable)
- **Contrast:** at least 4.5:1 for text up to 17 pt, and 3:1 for 18 pt+ or bold. Check both light and dark appearances.
- **Increase Contrast:** support `prefers-contrast: more` with the increased-contrast palette.
- **Keyboard:** every action must be reachable by keyboard, with a visible focus ring (tint color, 2–3 px, offset 2 px).
- **Labels:** give icon-only buttons a text label (`aria-label` plus a tooltip). Never let a toast that disappears be the only place important info appears.
- **Destructive actions:** require confirmation, and offer undo where possible.

## 8. Anti-AI-slop checklist
Generic AI-generated UIs share recognizable tells. An app that has **any** of these fails the "non-AI-slop" criterion:
- **Color:** purple-to-blue (or any) gradient backgrounds, gradient text, or neon glows; or more than one accent color competing.
- **Shape and effects:** glassmorphism on content cards, or drop shadows on everything; every card the same rounded box with an icon in a pastel circle at top left.
- **Layout:** a hero section, a "Welcome back! 👋" header, or a dashboard of vanity stat tiles that don't drive a decision; or centered everything with huge padding and small, low-contrast gray text.
- **Ornament:** emoji as icons, sparkle ✨ "AI" badges, or decorative illustrations or blobs.
- **Copy:** filler such as "Unleash your creativity", "Seamlessly", "Supercharge"; or labels that say what a thing *is* instead of what it *does*.
- **Inconsistency:** inconsistent radii, spacing, or icon families; or fake data left in the shipped UI.

**What native iOS looks like instead:** quiet grouped lists, one tint color, real content as the hero, plain verbs on buttons ("New Part", "Log Measurement", "Open in QIDI"), lots of hairlines and few shadows, and type doing the hierarchy.

## 9. Scoring rubric for design critics (1–10)
Score each criterion separately, then give an overall score. Every score must cite specific screens and elements (with screenshots) as evidence.

| Score | Non-AI-slop | Ease on the eyes | iOS nativity |
|---|---|---|---|
| 10 | Indistinguishable from a first-party Apple app; every element earns its place | Calm in light and dark, perfect contrast, generous rhythm, nothing glaring | Uses system colors, type scale, grouped lists, sheets and nav patterns exactly as HIG describes |
| 9 (shippable) | No slop tells; one or two trivial nits | Comfortable for hours of use, both modes | One or two minor deviations from HIG that a designer would notice |
| 7–8 | One slop tell or a noticeably generic screen | Mostly comfortable; a harsh spot (contrast, density, glare) | Recognizably iOS-inspired but with non-native components or a custom palette |
| 5–6 | Several tells | Fatiguing in one mode, cramped or noisy | Generic web app with rounded corners |
| ≤4 | Template/dashboard slop | Hard to read | Not iOS at all |

Gate: the overall score is the **minimum** of the three criteria, not the average.

Use the tokens in `ios-tokens.css` (copy it into the app).
