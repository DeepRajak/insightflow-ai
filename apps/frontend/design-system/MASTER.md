# InsightFlow AI — Design System MASTER
> Global Source of Truth. Page-specific overrides live in `pages/`. When a page file exists, its rules take precedence; otherwise these rules apply exclusively.

---

## 1. Identity & Philosophy

**Concept:** Editorial SaaS — the visual language of a premium printed journal applied to a modern data analytics product. Every screen reads like a well-composed broadsheet: information-dense but never cluttered, authoritative but never cold.

**Three laws:**
1. **Ink first.** High contrast. Every element earns its place.
2. **One accent.** Vermillion is a mark, not a mood. It appears on a single focal element per view.
3. **Mono for data, serif for narrative, sans for UI.** Never swap the roles.

---

## 2. Color Tokens

### 2.1 CSS Custom Properties (Light / Dark)

| Token | Light Value | Dark Value | Notes |
|---|---|---|---|
| `--background` | `38 30% 96%` → `#FAF7F2` | `30 8% 6%` → `#100E0B` | Paper / deep paper |
| `--foreground` | `0 0% 4%` → `#0A0A0A` | `38 30% 96%` → `#FAF7F2` | Ink / cream |
| `--card` | `38 33% 98%` → `#FFFEFB` | `30 8% 9%` → `#171410` | Card surface |
| `--card-foreground` | `0 0% 4%` | `38 30% 96%` | |
| `--primary` | `11 75% 47%` → `#D2391E` | `11 80% 58%` → `#E8522F` | Vermillion |
| `--primary-foreground` | `38 30% 96%` | `30 8% 6%` | |
| `--secondary` | `38 25% 92%` → `#EDE9E2` | `30 6% 14%` → `#201D1A` | |
| `--muted` | `38 25% 92%` | `30 6% 14%` | |
| `--muted-foreground` | `35 10% 38%` → `#605A4D` | `38 12% 70%` → `#B5AFA8` | |
| `--border` | `0 0% 10%` → `#1A1A1A` | `38 12% 75%` → `#C4BAAF` | Ink / cream |
| `--input` | `0 0% 82%` | `38 12% 25%` | |
| `--ring` | `11 75% 47%` | `11 80% 58%` | Focus ring — vermillion |
| `--radius` | `0.125rem` | same | Almost-sharp corners |
| `--destructive` | `0 70% 50%` → `#E03333` | `0 72% 51%` | |

### 2.2 Named Palette (Tailwind tokens)

```
ink.DEFAULT  #0A0A0A   — primary text, borders
ink.soft     #1A1A1A   — slightly lifted black
ink.mute     #605A4D   — captions, eyebrows, secondary labels

paper.DEFAULT  #FAF7F2 — page background
paper.soft     #F2EFE9 — section backgrounds, table stripes
paper.card     #FFFEFB — card/surface background

vermillion.DEFAULT  #D2391E — primary CTA, active state, accent mark
vermillion.soft     #EE6943 — hover state for vermillion elements
vermillion.ink      #A82C18 — pressed/active state, decorative tint

forest.DEFAULT  #1F4D3A — success states, "ready" status badges
```

### 2.3 Status Semantic Colors

| Status | Color | Usage |
|---|---|---|
| Ready / Success | `forest` `#1F4D3A` | EDA done, action succeeded |
| Analyzing / Active | `vermillion` `#D2391E` | Running process |
| Pending / Awaiting | `muted-foreground` `#605A4D` | Queued, waiting |
| Failed / Error | `destructive` `#E03333` | Error state |
| Warning | `#B45309` (amber-700) | Non-blocking advisory |

### 2.4 Chart Series Colors

Use in order. Never use red/green as the only differentiator between two data series.

```
1. #D2391E  vermillion    — series 1 / primary line
2. #1F4D3A  forest        — series 2
3. #2563EB  blue-600      — series 3
4. #B45309  amber-700     — series 4
5. #7C3AED  violet-600    — series 5
6. #0F766E  teal-700      — series 6
7. #9F1239  rose-900      — series 7
8. #78716C  stone-500     — series 8 / overflow
```

For single-series charts: always use `vermillion`. For donut/pie segments: start at forest, then step through the list.

---

## 3. Typography System

### 3.1 Typefaces & Roles

| Variable | Family | Role | Never use for |
|---|---|---|---|
| `--font-fraunces` | Fraunces | Display headings, pull quotes, decorative numerals | Body copy, UI labels, data |
| `--font-hanken` | Hanken Grotesk | Body text, UI copy, paragraphs | Headings, data labels |
| `--font-plex-mono` | IBM Plex Mono | Eyebrows, metadata, badges, data labels, code, nav items | Long-form prose |

**Font variation:** Fraunces is a variable font. Always set `fontVariationSettings: '"opsz" 144'` on display headings to get the widest optical size (most authoritative).

### 3.2 Type Scale

| Class | Font | Size | Weight | Leading | Tracking | Usage |
|---|---|---|---|---|---|---|
| `.type-display-xl` | Fraunces | `text-7xl` (72px) | 300 | `leading-[0.9]` | `tracking-tightest` (-0.04em) | Hero headings |
| `.type-display-lg` | Fraunces | `text-6xl` (60px) | 300 | `leading-[0.93]` | `tracking-tightest` | Page h1 |
| `.type-display-md` | Fraunces | `text-5xl` (48px) | 300 | `leading-[0.95]` | `tracking-tighter` (-0.02em) | Section headings |
| `.type-display-sm` | Fraunces | `text-3xl` (30px) | 300 | `leading-tight` | `tracking-tighter` | Card headings, dataset names |
| `.type-body-lg` | Hanken | `text-lg` (18px) | 400 | `leading-relaxed` (1.7) | default | Lead paragraphs, descriptions |
| `.type-body` | Hanken | `text-base` (16px) | 400 | `leading-relaxed` (1.65) | default | Standard body copy |
| `.type-body-sm` | Hanken | `text-sm` (14px) | 400 | `leading-relaxed` | default | Secondary copy, helper text |
| `.type-eyebrow` | Plex Mono | `text-[10px]` | 400 | — | `tracking-[0.2em]` | Section labels, metadata |
| `.type-label` | Plex Mono | `text-xs` (12px) | 500 | — | `tracking-[0.1em]` | Table headers, form labels |
| `.type-caption` | Plex Mono | `text-[10px]` | 400 | — | `tracking-[0.18em]` | Badge text, timestamps |
| `.type-data-lg` | Plex Mono | `text-3xl`+ | 400 | — | default | KPI values, big numbers |
| `.type-code` | Plex Mono | `text-sm` (14px) | 400 | `leading-relaxed` | default | SQL blocks, code output |

**Rules:**
- Minimum body text: 16px on mobile. Never below 12px for any visible text.
- Eyebrow text is always `uppercase`. Never use title-case for eyebrows.
- Numbers in data contexts always use `.tabular` (`font-feature-settings: "tnum" 1, "lnum" 1`).
- Line length: 60–75 characters for body prose on desktop; 35–55 on mobile.

---

## 4. Spacing System

All spacing uses an **8pt grid**. Use multiples of 4pt (0.25rem) for tight contexts.

| Token | Value | Usage |
|---|---|---|
| `space-1` | 4px | Tight icon gaps, inline badges |
| `space-2` | 8px | Default gap within a component |
| `space-3` | 12px | Gap between related elements |
| `space-4` | 16px | Section-internal padding |
| `space-6` | 24px | Between card and its neighbor |
| `space-8` | 32px | Between logical sections within a page |
| `space-10` | 40px | Section gutter (main content padding-y) |
| `space-12` | 48px | Between page-level sections |
| `space-16` | 64px | Major section breaks |
| `space-20` | 80px | Hero / landing section padding |

**Container:** `max-w-[1400px]` centered, `px-6` (1.5rem) horizontal padding. Inherits from `tailwind.config.ts` container config.

---

## 5. Border & Radius

**Core rule:** `--radius: 0.125rem`. Everything is nearly-square. This is intentional — it reinforces the editorial print aesthetic.

| Context | Class | Computed |
|---|---|---|
| Default (cards, inputs, buttons) | `rounded-lg` | `0.125rem` |
| Slightly softer | `rounded-md` | `calc(0.125rem - 1px)` ≈ 0 |
| Sharp (decorative blocks, status marks) | `rounded-none` | `0` |

**Never** use `rounded-full` except for avatar circles and loading spinners.

**Editorial hard shadow:** `shadow-[4px_4px_0_#0A0A0A]` — used on dropdown menus and overlay surfaces to create a print-like lifted effect without blur.

---

## 6. Elevation & Shadow Scale

InsightFlow uses **hard offset shadows** (no blur) in editorial contexts. Use Tailwind's standard `shadow-sm` / `shadow` only for generic shadcn components. For custom editorial components:

| Level | Value | Usage |
|---|---|---|
| Flat | none | Default state for cards, inputs |
| Lifted | `shadow-[2px_2px_0_hsl(var(--border))]` | Hover state on interactive cards |
| Raised | `shadow-[4px_4px_0_#0A0A0A]` | Dropdowns, active popovers |
| Modal | `shadow-[8px_8px_0_#0A0A0A]` | Dialogs, sheets |

In dark mode, replace `#0A0A0A` with `hsl(var(--border))` (the cream border token).

---

## 7. Z-Index Scale

| Layer | Value | Elements |
|---|---|---|
| Base content | `z-0` | Normal page content |
| Sticky nav | `z-30` | App layout header |
| Drawer / slide-over | `z-40` | Insights drawer |
| Dropdown / popover | `z-50` | DropdownMenu, Popover, Tooltip |
| Modal / dialog | `z-60` | Dialog, Sheet (use `z-[60]`) |
| Toast | `z-70` | Sonner toasts (use `z-[70]`) |
| Cursor / overlay max | `z-[9999]` | Only if absolutely required; document the reason |

**Rule:** Never use arbitrary `z-[9999]` without a comment explaining why. Prefer the scale above.

---

## 8. Animation & Motion

### 8.1 Duration Tokens

| Token | Value | Usage |
|---|---|---|
| `duration-fast` | 150ms | Hover color/opacity transitions |
| `duration-base` | 250ms | State changes (button active, tab switch) |
| `duration-slow` | 400ms | Drawer slide, modal open |
| `duration-crawl` | 500ms | Page entrance, hero reveals |

### 8.2 Easing

| Curve | Tailwind | Usage |
|---|---|---|
| `ease-out` | `ease-out` | Enter transitions (things arriving on screen) |
| `ease-in` | `ease-in` | Exit transitions (things leaving) |
| `ease-in-out` | `ease-in-out` | State toggles (expand/collapse) |
| `linear` | `linear` | Continuous loops only (shimmer, marquee, spinner) |

### 8.3 Standard Keyframes (defined in tailwind.config.ts)

| Animation | Duration | Usage |
|---|---|---|
| `animate-fade-in` | 0.5s ease-out | Page-level section entrance |
| `animate-shimmer` | 2s linear infinite | Skeleton loading states |
| `animate-marquee` | `--duration` linear infinite | Logo / ticker strips |
| `animate-accordion-down/up` | 0.2s ease-out | Accordion expand/collapse |
| `animate-spin` (standard) | 1s linear infinite | Loading spinners only |
| `animate-ticker-pulse` | 2s ease-in-out infinite | KPI live indicators |

### 8.4 Framer Motion Conventions

```ts
// Page section entrance — use across all (app) pages
const sectionVariants = {
  hidden: { opacity: 0, y: 8 },
  visible: { opacity: 1, y: 0, transition: { duration: 0.4, ease: 'easeOut' } },
}

// List item stagger — datasets, dashboard cards
const listItemVariants = {
  hidden: { opacity: 0, y: 6 },
  visible: (i: number) => ({
    opacity: 1, y: 0,
    transition: { duration: 0.3, delay: Math.min(i * 0.04, 0.4), ease: 'easeOut' },
  }),
}

// Collapsible section (connector tray etc.)
const collapseVariants = {
  initial: { opacity: 0, height: 0 },
  animate: { opacity: 1, height: 'auto', transition: { duration: 0.4 } },
  exit: { opacity: 0, height: 0, transition: { duration: 0.25 } },
}
```

**Rules:**
- Stagger cap: `Math.min(index * 0.04, 0.4)` — never stagger beyond 400ms total.
- `prefers-reduced-motion`: wrap entrance animations in a check. With Framer Motion, use `useReducedMotion()` and set `duration: 0` when true.
- Never animate `width`, `height`, `top`, `left` directly — use `transform` + `opacity` only.
- Exit animations should be 60% of enter duration.

---

## 9. Component Patterns

### 9.1 Button System

There are **two button registers** in this codebase. Know which to use:

#### Editorial Button (bespoke — used for primary page CTAs)
```tsx
// Primary CTA
<button className="inline-flex items-center gap-2 border border-foreground bg-foreground px-5 py-3 font-mono text-[10px] uppercase tracking-[0.2em] text-background transition-colors hover:bg-vermillion hover:border-vermillion">

// Secondary / outline
<button className="inline-flex items-center gap-2 border border-foreground/40 px-4 py-2 font-mono text-[10px] uppercase tracking-[0.2em] text-foreground transition-colors hover:border-foreground">

// Ghost / nav action
<button className="inline-flex items-center gap-1.5 border-b-2 px-3 py-2 font-mono text-[10px] uppercase tracking-[0.2em] transition-colors border-transparent text-muted-foreground hover:border-foreground/30 hover:text-foreground">
```
Use for: page-level CTAs, nav items, filter tabs, connector actions.

#### shadcn `<Button>` (component — used inside modals, forms, AI chat)
```tsx
<Button variant="default" />   // filled, vermillion via --primary
<Button variant="outline" />   // bordered
<Button variant="ghost" />     // no border
<Button variant="destructive" />
```
Use for: dialog actions, form submissions, any button inside a shadcn component tree.

**Rule:** Never mix registers on the same visual layer. An editorial page uses editorial buttons; a shadcn `<Dialog>` uses `<Button>`.

**Loading state:** Editorial buttons — replace icon with `<Loader2 className="h-3 w-3 animate-spin" />` and add `disabled` + `pointer-events-none opacity-70`. shadcn buttons — same pattern.

**Disabled:** `opacity-50 cursor-not-allowed pointer-events-none`.

### 9.2 Cards

```tsx
// Editorial card — flat with optional lifted hover
<div className="border border-foreground/15 bg-paper-card p-6 transition-shadow hover:shadow-[2px_2px_0_hsl(var(--border))]">

// Data card — KPI display
<div className="border border-foreground/20 bg-paper-soft p-5">
  <span className="eyebrow">Metric Label</span>
  <p className="mt-1 font-mono text-4xl tabular">{value}</p>
</div>

// Active / selected card — vermillion border mark
<div className="border-l-2 border-l-vermillion border border-foreground/10 bg-paper-card pl-4">
```

### 9.3 Status Badges

```tsx
// Pattern: border + icon + mono text
<span className={cn(
  'inline-flex items-center gap-1.5 border px-2.5 py-1 font-mono text-[10px] uppercase tracking-[0.18em]',
  status === 'done'    && 'text-forest border-forest/40',
  status === 'running' && 'text-vermillion border-vermillion/40',
  status === 'pending' && 'text-muted-foreground border-foreground/20',
  status === 'failed'  && 'text-destructive border-destructive/40',
)}>
  <Icon className="h-3 w-3" />
  {label}
</span>
```

### 9.4 Form Inputs

```tsx
// Editorial input — used in standalone forms
<div className="space-y-1.5">
  <label className="font-mono text-[10px] uppercase tracking-[0.2em] text-muted-foreground">
    Field Label <span aria-label="required" className="text-vermillion">*</span>
  </label>
  <input className="w-full border border-foreground/20 bg-paper-soft px-3 py-2.5 font-sans text-sm text-foreground placeholder:text-muted-foreground focus:border-foreground focus:outline-none" />
  <p className="font-mono text-[10px] text-muted-foreground">Helper text here.</p>
</div>

// Error state — add to input
className="border-destructive focus:border-destructive"
// Error message — add below input
<p role="alert" className="font-mono text-[10px] text-destructive">Error message.</p>
```

**Rules:**
- All inputs must have a visible label (never placeholder-only).
- Validate on `blur`, not `onChange`.
- Required fields get `*` in vermillion.
- Error messages live below the field, use `role="alert"`.
- Mobile input height minimum 44px. Use `py-3` to achieve this.

### 9.5 Navigation (App Layout)

The sticky masthead follows this structure:
1. **Folio strip** — font-mono eyebrow, publication date, user email. Height: `h-7`.
2. **Banner** — logo + desktop nav + bell + user menu. Height: `h-16`.
3. **Mobile dropdown** — full-width, opens below banner.

Active nav state: `border-b-2 border-vermillion text-foreground`.
Inactive state: `border-b-2 border-transparent text-muted-foreground`.

**Mobile:** Nav collapses behind hamburger at `lg` breakpoint. Mobile nav is a full-width dropdown on `border-t-2 border-foreground bg-paper-card`.

### 9.6 Empty States

```tsx
<div className="relative border border-dashed border-foreground/30 bg-paper-soft p-12 text-center">
  <div className="grain pointer-events-none absolute inset-0 opacity-30" />
  <div className="relative">
    <span className="font-serif text-6xl italic text-vermillion/30">∅</span>
    <h2 className="mt-4 font-serif text-3xl font-light italic leading-tight" style={{ fontVariationSettings: '"opsz" 144' }}>
      Nothing here yet
    </h2>
    <p className="mx-auto mt-2 max-w-md font-serif text-base italic text-muted-foreground">
      Descriptive line. Point toward the primary action.
    </p>
    {/* Editorial CTA button */}
  </div>
</div>
```

**Rules:** Empty states always include: symbol/illustration, headline, description, and one primary action. The `∅` character is the canonical empty-state symbol. Optionally substitute a relevant Lucide icon at `h-12 w-12 text-vermillion/30`.

### 9.7 Loading Skeletons

```tsx
// Standard skeleton pulse — matches editorial palette
<div className="h-{n} w-{n} animate-pulse bg-foreground/10" />

// Skeleton row pattern (e.g. dataset list)
<div className="flex items-center gap-6 border-b border-foreground/10 py-5">
  <div className="h-10 w-12 animate-pulse bg-foreground/10" />
  <div className="flex-1 space-y-2">
    <div className="h-3 w-24 animate-pulse bg-foreground/10" />
    <div className="h-7 w-2/3 animate-pulse bg-foreground/10" />
    <div className="h-3 w-40 animate-pulse bg-foreground/10" />
  </div>
</div>
```

**Rule:** Show skeletons for any load that takes more than 300ms. Never show a blank space or an empty axis frame. Skeleton elements must exactly mirror the shape of the real content.

### 9.8 Toasts (Sonner)

- Auto-dismiss: 4 seconds.
- Success: green check. Error: red `X`. Info: neutral. Warning: amber.
- Do not use toasts for confirmations of destructive actions — use a `<Dialog>`.
- Never steal focus. Toasts are `aria-live="polite"` via Sonner defaults.

### 9.9 Dropdown Menus

```tsx
// Editorial hard shadow on dropdowns
<DropdownMenuContent className="rounded-none border-foreground bg-paper-card shadow-[4px_4px_0_#0a0a0a]">
```

In dark mode the shadow color should be `hsl(var(--border))`.

### 9.10 Page Masthead (content header)

Every `(app)` page opens with:

```tsx
<header className="border-b border-foreground/20 pb-6">
  <div className="flex flex-wrap items-end justify-between gap-4">
    <div>
      <span className="eyebrow">Volume I · Section N</span>
      <h1 className="mt-2 font-serif text-5xl font-light leading-[0.95] tracking-tightest sm:text-6xl"
          style={{ fontVariationSettings: '"opsz" 144' }}>
        The <span className="italic text-vermillion">Noun</span>
      </h1>
      <p className="mt-3 max-w-xl font-serif text-base italic leading-relaxed text-muted-foreground">
        One to two lines describing this section.
      </p>
    </div>
    {/* Primary CTA on right */}
  </div>
</header>
```

The italic vermillion word in the h1 is the editorial signature. Every page title should have exactly one italicised vermillion word (the key noun of that page).

---

## 10. Data Visualization

### 10.1 Chart Tooltip

```ts
export const tooltipStyle: React.CSSProperties = {
  background: '#FFFEFB',          // paper.card
  border: '1px solid #0A0A0A',    // ink
  borderRadius: 0,
  padding: '6px 10px',
  fontFamily: 'var(--font-plex-mono), monospace',
  fontSize: 11,
  color: '#0A0A0A',
  boxShadow: '4px 4px 0 #0A0A0A', // editorial hard shadow
}
```

Dark mode: swap to `background: '#171410'`, `color: '#FAF7F2'`, `border: '1px solid #C4BAAF'`, `boxShadow: '4px 4px 0 #C4BAAF'`.

### 10.2 Chart Grid & Axes

- Grid lines: `stroke="#0A0A0A" strokeOpacity={0.08}` (light) / `stroke="#FAF7F2" strokeOpacity={0.1}` (dark)
- Axis text: `fill="#605A4D"` (ink.mute), `fontFamily: 'var(--font-plex-mono)'`, `fontSize: 10`
- Always show axis labels with units. Never rotate labels on mobile — shorten instead.
- For time series: label granularity (day / week / month) must appear in the axis.

### 10.3 Chart Type Selection

| Data need | Chart type | Library |
|---|---|---|
| Trend over time | Line / Area | Recharts |
| Category comparison | Horizontal Bar | Recharts |
| Part-of-whole (≤5 categories) | Donut | Recharts |
| Distribution | Histogram | Recharts |
| Correlation | Scatter | Recharts |
| Relationship matrix | Heatmap | Recharts |
| Multi-series comparison | Grouped Bar | Recharts |
| Range / outliers | Box Plot | Recharts |

**Never** use pie charts with more than 5 segments — use a horizontal bar chart instead.

### 10.4 Chart Accessibility

- Supply a `<title>` and `<desc>` inside every SVG chart.
- Add an `aria-label` on the chart wrapper describing the key insight.
- Never use color as the only distinguishing factor between series — add a legend with text labels.
- Provide a "View as table" option on any chart used for decision-making.

---

## 11. Responsive Breakpoints

| Name | Min-width | Usage |
|---|---|---|
| `sm` | 640px | Show index numbers, expand dataset meta |
| `md` | 768px | Two-column layouts, show subtitle in header |
| `lg` | 1024px | Desktop nav visible, sidebar visible |
| `xl` | 1280px | Wider dashboard grid, user name in header |
| `2xl` | 1400px | Max container width |

**Mobile-first.** All components are designed at 375px and scaled up.

---

## 12. Accessibility Baseline

- **Color contrast:** All body text ≥ 4.5:1. Large display text (24px+ bold) ≥ 3:1. Data glyphs ≥ 3:1.
- **Focus rings:** `focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2` — never remove focus rings.
- **Keyboard navigation:** Tab order must match visual reading order. All interactive elements reachable by keyboard.
- **Aria labels:** All icon-only buttons (`aria-label="…"`). All status badges add `role="status"` where live.
- **Reduced motion:** Wrap Framer Motion entrance animations with `useReducedMotion()`. Set `duration: 0` when true.
- **Form accessibility:** Every `<input>` has a `<label>` with a matching `htmlFor`. Error messages use `role="alert"`.
- **Skip link:** The app layout must include a `<a href="#main-content" className="sr-only focus:not-sr-only">Skip to content</a>` as the first focusable element.

---

## 13. Page Anatomy (App Shell)

```
┌─────────────────────────────────────────────────────┐
│  FOLIO STRIP  (h-7, z-30)  · date · description     │
├─────────────────────────────────────────────────────┤
│  BANNER  (h-16, z-30)  logo · nav · bell · user     │
├─────────────────────────────────────────────────────┤
│                                                     │
│  MAIN  (container · py-10)                          │
│  ┌─ Page Masthead (border-b) ───────────────────┐   │
│  │  eyebrow / h1 / description / primary CTA    │   │
│  └──────────────────────────────────────────────┘   │
│                                                     │
│  ┌─ Content Section ─────────────────────────────┐  │
│  │  (space-y-10 between sections)                │  │
│  └────────────────────────────────────────────── ┘  │
│                                                     │
├─────────────────────────────────────────────────────┤
│  FOOTER FOLIO  (py-4)  · copyright · tech stack     │
└─────────────────────────────────────────────────────┘
```

Slide-over `<InsightsDrawer />` mounts at `z-40` and overlays the entire shell.

---

## 14. Anti-Patterns — Do Not Do These

| Anti-pattern | Why |
|---|---|
| Emojis as UI icons | Inconsistent rendering, can't be styled with tokens |
| `rounded-full` on non-circular elements | Breaks editorial sharpness |
| `rounded-2xl` or `rounded-3xl` anywhere | Same |
| Using `blue-*` as primary interactive color | Vermillion is the one accent — blue is chart series 3 only |
| Mixing filled and outline icon styles in the same nav | Breaks visual coherence |
| `z-[9999]` without a comment | Causes stacking context nightmares |
| Placeholder-only form labels | Accessibility failure |
| Animating `height` or `width` directly | Causes layout thrashing — use `max-height` or Framer `height: 'auto'` |
| Adding `rounded-md` from shadcn default to editorial bespoke buttons | Wrong register — editorial buttons are square |
| Using the `<Button>` component for editorial-style CTAs | Wrong register — use the raw className pattern |
| More than one vermillion element per visual region | Destroys the "single accent mark" rule |
| `font-sans` for eyebrows or data labels | Wrong register — use `font-mono` |
| `font-serif` for UI labels, buttons, or form fields | Wrong register — use `font-mono` or `font-sans` |
| Infinite decorative animations (bounce, pulse on icons) | Distracting; reserve for loading states only |
| Hard-coding `#0A0A0A` for dark mode shadows | Use `hsl(var(--border))` so dark mode adapts |

---

## 15. Pre-Delivery Checklist

Before shipping any new page or component:

**Typography & Color**
- [ ] Heading uses `font-serif` with `fontVariationSettings: '"opsz" 144'`
- [ ] Labels / metadata use `font-mono` with `uppercase tracking-[0.2em]`
- [ ] Vermillion appears on at most one focal element per view
- [ ] Text contrast ≥ 4.5:1 in both light and dark mode

**Interaction**
- [ ] All buttons have hover + active states
- [ ] Loading states replace icons with `<Loader2 className="animate-spin" />`
- [ ] Disabled states use `opacity-50 cursor-not-allowed pointer-events-none`
- [ ] Focus rings visible (`focus-visible:ring-2 focus-visible:ring-ring`)
- [ ] Destructive actions use a confirmation dialog (not just a toast)

**Layout**
- [ ] Mobile (375px) tested — no horizontal scroll
- [ ] Container `max-w-[1400px]` with `px-6` respected
- [ ] Fixed/sticky elements have safe padding so scroll content isn't hidden
- [ ] Spacing follows 8pt grid

**Animation**
- [ ] Enter uses `ease-out`, exit uses `ease-in`
- [ ] No animation exceeds 500ms
- [ ] Stagger capped at 400ms total
- [ ] `useReducedMotion()` applied to all Framer Motion entrances

**Data / Charts**
- [ ] Chart series uses the ordered color list from §2.4
- [ ] Tooltip uses `tooltipStyle` from `shared-styles.ts`
- [ ] Empty chart state shows meaningful message, not blank axes
- [ ] Legend present for multi-series charts

**Accessibility**
- [ ] Icon-only buttons have `aria-label`
- [ ] Form inputs have visible `<label>` with `htmlFor`
- [ ] Error messages use `role="alert"`
- [ ] SVG charts have `<title>` + `aria-label` on wrapper
