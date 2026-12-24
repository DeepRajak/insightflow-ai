# InsightFlow design system

The one place for how the site looks and moves. It describes what the code does today. When the two differ, fix one of them.

## 1. Idea

The analyst that shows its receipts. Findings are set like a headline, evidence like a printed record.

1. **Ink first.** Strong contrast, and nothing on the page that says nothing about the data.
2. **One accent.** Red marks what changed in the data, or what disagrees with it. Buttons are ink.
3. **One typeface, two widths.** Narrow for headings, regular for everything else. Monospace is for code and keys.

## 2. Colour

There is one mode, light. There is no dark mode.

### 2.1 Names to use (`tailwind.config.ts`)

| Token | Value | For |
|---|---|---|
| `paper` | `#FAF7F2` | Text on ink. The page itself is `background`, a hair darker |
| `paper-soft` | `#F2EFE9` | A section that should stand apart |
| `paper-card` | `#FFFEFB` | Sheets, cards, inputs |
| `ink` | `#0A0A0A` | Text, borders, buttons |
| `ink-mute` | `#605A4D` | Captions and second-rank text. The lightest grey allowed for words |
| `vermillion` | `#D2391E` | What changed, the underline of a pressed figure |
| `vermillion-ink` | `#A82C18` | Red words, and red areas with words on them |
| `forest` | `#1F4D3A` | A check that passed |

### 2.2 CSS variables (`app/globals.css`)

`--background`, `--border` and the rest exist for the Radix-based parts in `components/ui`. New work uses the names above.

### 2.3 State

A colour never carries a state alone: there is always a word or an icon beside it.

### 2.4 Chart series

Use in order, for telling categories apart. The order was checked for colour-blind readers and
for contrast on `paper-card`. Red is not in the list, because here it always means "this changed".

```
1. #1A7F50  green
2. #BD8000  ochre
3. #2F6DB0  blue
4. #94407F  plum
5. #00A3B4  teal
   #8A8375  grey, for everything else in one group. Never reuse a colour.
```

A chart with one series is ink. Red marks only the bar or point that changed, or the one being talked about.

## 3. Type

**Special Gothic** (open licence, self-hosted in `app/fonts`), one variable file with weight 400 to 700 and width 75% to 100%.
It was chosen by setting real findings and tables in six typefaces: the narrow cut holds a whole finding in two or three
lines, and its figures are open and line up in columns.

| Role | How |
|---|---|
| Every heading, large figures | `heading-display` plus a size. Do not add weight, tracking, leading or italics |
| Body, labels, buttons, tables | The default, `text-base` or `text-sm`, weight 400 or 500 |
| Emphasised figures | `font-semibold` |
| Columns of figures | `tabular` |
| SQL, JSON, keys | `font-mono` (Spline Sans Mono), and nothing else |

**Scale:** 13, 14, 16, 18, 21, 25, 31, 39, 49, 61, 76, 96 px. Line height is part of each size. Nothing is set below 13px.

**Rules**
- Sentence case everywhere. No all-caps labels, no letter-spaced labels.
- No label above a heading unless it tells the reader something the heading does not.
- Never put one word of a heading in italics or in red.
- Join facts with a comma or a new line, not with a middle dot. No arrows after link text.
- Lines of prose stay under about 70 characters.

**Preview images** (`app/**/opengraph-image.tsx`) cannot use a variable font, so `app/fonts/og` holds three fixed cuts of the same faces.

## 4. Space

Steps of 4px, in Tailwind's names. The container is 1400px wide at most with 24px at the sides. Public sections have `py-16 md:py-24`.
Inside the app, sections of a page are 48 to 64px apart.

## 5. Corners, lines and shadows

- Corners are square. Only spinners and avatars are round.
- A border is a full ink line. A lighter line (`border-ink/20`) separates rows.
- Shadows are hard and offset, never blurred: `shadow-[8px_8px_0_#0A0A0A]` for a sheet, `shadow-[4px_4px_0_#0A0A0A]` for a menu.
- No gradients, no soft grey shadows, no tinted rounded cards.

## 6. Layers

Sticky headers `z-30`, side drawers `z-40`, menus and the landing header `z-50`, dialogs `z-[60]`, toasts above them.

## 7. Words

- Say what happened, then what to do. "The server did not answer. Try again."
- "Investigation", "finding", "receipt", "check". Not "insight", "KPI", "indicator" or "AI-powered".
- A figure is shown with what it is compared to, or not at all.
- Sample data is always the same made-up outdoor shop, and always says so.

## 8. Motion

### 8.1 Rules
- Only `transform`, `opacity` and `clip-path` move. Never `width`, `height`, `top` or `left`.
- Hovers take 150ms, state changes 250ms, entrances up to 600ms. A list may add 40ms per row, 400ms in all.
- **The finished state is what the markup shows by itself.** Motion takes something away at first and gives it back. So the page is
  complete without JavaScript, in print and under reduced motion.
- A chart or a table is flat and readable once it is on screen, whatever the scroll does.
- One rule in `globals.css` stops every CSS animation under `prefers-reduced-motion`.

### 8.2 Pieces (`components/motion`)

They use no animation library. All of them share one scroll listener and one frame loop.

| Piece | What it does | Where |
|---|---|---|
| `Lift` | A sheet picked up off the desk by scrolling. Flat once it is on screen | Panels, sheets |
| `Parallax` | Layers move at different speeds | Illustrations and sheets, never body text on app pages |
| `Reveal` | One entrance, once | Lists. Not on every section |
| `Tilt` | Turns toward the pointer | Tiles |
| `useScrollProgress` | An element's scroll progress, 0 to 1 | Write it to a transform, or to a `--p` variable on an element with `data-motion` |

`data-motion` marks whatever these pieces move. Print and reduced motion reset it.

### 8.3 3D (`components/three`)

- Every scene is first an SVG drawing of the same thing through the same camera (`engrave.ts`). The drawing is on the page from the start.
- `useScene` decides whether three.js loads at all. It stays away under reduced motion, with data saver on, on slow connections, with
  less than 4 GB of memory or four cores, and without a graphics card. If anything fails, the drawing stays.
- On the landing page it waits for the first scroll, touch, key or pointer move. `SeriesRelief`, the reader's own series, waits for a
  quiet moment and a screen at least 1024px wide.
- A scene draws a frame only when something changed, and nothing while it is off screen or the tab is hidden.
- It looks like print: bare paper on top, solid ink in front, ruled lines on the side. No lights, no materials.

## 9. Parts

### 9.1 Buttons and links
- App: `action('primary' | 'secondary' | 'small' | 'quiet')` from `components/shared/action.tsx`.
- Public pages: `ActionLink` with `tone="ink" | "outline" | "paper"`.
- One primary button per view. A button is at least 40px high, 48px on public pages.
- A busy button keeps its size and says what it is doing: "Saving…".

### 9.2 Sheets
`border border-ink bg-paper-card`, with the hard shadow when it lies on top of something.

### 9.3 Forms
Every field has a visible label. Errors stand under the field with `role="alert"` and say how to fix it. See `components/shared/form-field.tsx`.

### 9.4 Loading, empty and failed
- Loading: grey blocks (`animate-pulse bg-ink/10`) in the shape and height of what is coming.
- After 4 seconds, `WakingNotice` says that the free server is waking up.
- Empty: a heading, one sentence and one thing to do.
- Failed: what did not load, that nothing is lost, and "Try again".

### 9.5 Menu
The entry of the page being shown is ink with an ink line under it (`aria-current="page"`). The others are `ink-mute`. Red is never used
for "you are here". Below 1024px the menu folds behind one button.

### 9.6 Page title
`heading-display text-5xl sm:text-6xl`, one sentence under it, the one main action on the right, an ink line below.

## 10. Charts

- Styles for axes, grid and tooltips are in `components/charts/shared-styles.ts`. Do not repeat them.
- Bars start at zero. A missing value is a gap, never a zero.
- Every chart has a text beside it or an `aria-label` that says what it shows, and a table when people decide from it.
- More than five parts of a whole: horizontal bars, not a pie.

## 11. Access

- Words 4.5:1 against what is behind them, lines and marks 3:1.
- Focus is always visible: `focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-ink`, and `outline-paper` on a dark section. Never vermillion: it marks what changed.
- Headings go down one level at a time. In a `<dl>`, a group is one `<div>` with its `dt` and `dd` directly inside.
- An icon button has an `aria-label`. A table's header cells have a `scope`.
- Every page works at 320px without scrolling sideways. Wide tables scroll inside their own box.
