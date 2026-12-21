# PulseLine design system — "Clinical Intelligence"

Premium clinical clarity: white-first surfaces, one teal accent, quiet type, and evidence visible on
every number. The system is implemented once in `web/tailwind.config.ts`, `web/app/globals.css`,
`web/components/ui.tsx` and `mobile/src/theme.ts`.

## 1. Colour tokens

| Token | Value | Use |
| --- | --- | --- |
| `accent` | `#087F8C` | Primary actions, links, active nav, focus |
| `accent-deep` | `#07545B` | Hover/pressed, emphasis text, deep panels |
| `accent-soft` / `mint-soft` | `#E5F5F1` | Selected chips, icon tiles, soft banners |
| `canvas` | `#F6F9F8` | App background |
| `surface` | `#FFFFFF` | Cards, headers, sheets |
| `ink` | `#172B32` | Primary text |
| `muted` | `#62757B` | Secondary text, metadata |
| `line` | `#E2EBE9` | Hairline borders (1px, no heavy shadows) |
| `mint` | `#16845B` | Success, published price |
| `gold` | `#A9680A` | Warning, modelled estimate |
| `alert` | `#B42332` | Error, emergency |
| `info` | `#2563A6` | Informational, government rate |

Legacy names (`gold`, `mint`, `night`, `accent-soft`) were retained as aliases so the entire 1.x screen
set re-skinned at once; `night` is now deep teal, never navy.

**Banned:** violet/indigo gradients, neon glows, glassmorphism panels, translucent dark full-page
backgrounds, per-card rainbow gradients, text-clipped gradients.

## 2. Typography

- **Inter Variable** (self-hosted via `@fontsource-variable/inter`) — UI and display.
- **Noto Sans Devanagari** (self-hosted) — Hindi strings, weighted 400–700.
- Display: 26–32px / 600 / `-0.025em`. Section: 17–21px / 600 / `-0.02em`.
- Body: 13.5–14.5px / 1.6–1.7. Metadata: 11–12px, `muted`.
- Numbers always use `.tabular` (`font-variant-numeric: tabular-nums`).
- No weight above 600 at display sizes; no letter-spacing below `-0.03em`.

## 3. Space, radius, elevation

- 4px base scale; page gutters 16px (mobile) / 28px (desktop); max content width 1280px.
- Radii: `xl` 12px (controls), `2xl` 16px (cards), `3xl` 24px (hero only), pills for chips.
- Elevation: borders carry structure; at most one soft shadow (`shadow-card`) plus `shadow-lift` for
  overlays. No glow shadows.

## 4. Components (`web/components/ui.tsx`)

| Primitive | Notes |
| --- | --- |
| `Card` | `border-line`, white, 16px radius; padding 16px + `sm:20px` |
| `Button` / `LinkButton` | `primary` (solid teal) / `secondary` (outlined) / `ghost` / `danger` / `quiet`; heights 36/44/48 |
| `Badge` | tones neutral/accent/info/mint/gold(alert); 11px semibold, pill |
| `Provenance` | Renders the evidence contract: Published price · Government rate · Modelled estimate · No price on record |
| `PageHeader` | Breadcrumbs + eyebrow + title + description + actions |
| `Breadcrumbs` | `/`-separated, `aria-current="page"` on the leaf |
| `Tabs` / `Stepper` | Real listbox/step semantics, horizontal scroll under 360px |
| `Notice` | info/success/warning/danger banners with a title |
| `Field/Input/Select/Textarea` | 44px controls, visible label, teal focus ring |
| `EmptyState` | Never fabricates: says why the surface is empty and what to do |
| `Skeleton`, `ErrorNote`, `Modal` | Loading, `role="alert"`, focus-return dialog |
| `money`, `dateShort`, `cx` | `₹` with Indian grouping, `dd Mon yyyy` |

## 5. Glass surfaces

One glass language covers the chat and voice surfaces; everything else stays flat white.

| Utility | Used on | Rules |
| --- | --- | --- |
| `.glass-panel` | chat composer, sources panel, welcome hero, voice transcript, voice page headers | white → mint tint at 10–14% opacity, 1px white edge plus a `#E2EBE9` hairline, `backdrop-filter: blur(22px) saturate(155%)` |
| `.glass-tile` | facility cards, prompt cards, voice secondary buttons, transcript bubbles | 78% white → 58% mint, 16px blur, no heavy shadow |
| `.glass-tile-lowest` | the cheapest facility card only | teal 34% border + 16% ring; the price also carries a `LOWEST` chip so the state is never colour-only |
| `.glass-bar` | chat header, voice header | 72% white, bottom hairline |
| `.clinical-wash` | chat and voice backgrounds | three soft mint radial washes on `#F6F9F8` — light-first, never a navy page |

Fallbacks: browsers without `backdrop-filter` get solid white (`@supports not`). Glass is never placed
on top of data tables or forms, where transparency would cost legibility.

## 6. Navigation model

```
Home            /app
Find care       /app/finder · /app/directory · /app/specialities · /app/compare
Cost intelligence /app/estimator · /app/rates · /app/provider-prices
My health       /app/assistant · /app/reports · /app/planner (+ appointments tab)
Support         /app/emergency · /app/profile
Admin           /admin (role === "admin" only)
```

- Desktop: 248px light rail with grouped labels, persistent "Serving Bhopal" chip and 108 footer.
- Top bar: breadcrumbs (desktop), global search → `/app/directory?q=`, emergency pill, profile menu
  (language EN/हिं, appointments, privacy, admin, sign out).
- Mobile: 5-slot bottom bar (Home, Find care, Costs, Assistant, Menu) + full-height drawer.
- Assistant is a `bare` full-height surface with its own light history rail and a home affordance.

## 7. Evidence rules in the UI

1. A number never appears without its evidence type (`Provenance`).
2. Published price, government rate and modelled estimate are visually distinct and never averaged
   into one unlabelled figure.
3. Empty results stay empty; gaps are named ("No price on record", "Unverified listing").
4. Cost is never used as a ranking signal; comparison explains evidence, not "best".
5. Assistant engine labels name the actual source (`pricing_engine`, `grounded_kb_fallback`) and never
   imply a live model or a working voice channel when one is not configured.

## 8. Accessibility (WCAG 2.2 AA)

- Skip link, single `<main id="main">`, landmark `nav`/`header`/`footer` elements.
- Visible 2px teal focus ring (`:focus-visible`) on every interactive element; 44px minimum targets.
- Contrast: ink on canvas ≈ 13:1, muted on white ≈ 5.1:1, white on accent ≈ 4.9:1.
- Status changes announced with `role="status"` / `role="alert"`; progress bars carry text labels.
- `prefers-reduced-motion` disables all animation, including the voice orb.
- Language switcher sets `<html lang>`; Devanagari falls back to Noto Sans Devanagari.

## 9. Responsive behaviour

- 320–480px: single column, stacked actions, sticky bottom bar, chat composer pinned above the
  keyboard (`interactiveWidget: resizes-content`).
- 768px: two-column card grids, table horizontal scroll (`min-w` + `overflow-x-auto`).
- 1024px+: persistent rail, 1280px content, three-column discovery grids.
- No layout is a shrunk desktop: filters become sheets, tabs scroll, and tables keep their own axis.

## 10. Copy conventions

- Sentence case; no exclamation marks; no "AI magic" phrasing.
- Say what a thing is, then its limit: "Directory listing — not verified a price or availability".
- Time and money formats: `₹4,098`, `20 Dec 2026`, distances `≈ 4.2 km (locality)`.
- Hindi is provided for navigation and primary actions only; clinical/pricing copy stays English until
  reviewed translations exist.
