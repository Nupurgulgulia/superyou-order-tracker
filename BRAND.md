# BRAND.md: SuperYou brand system for the tracker

Single source of truth: [`frontend/src/styles/brand.css`](frontend/src/styles/brand.css). The Tailwind theme ([`frontend/tailwind.config.js`](frontend/tailwind.config.js)) points at those CSS variables. Components use only tokens; no hex values or font names appear anywhere else.

**Status: provisional.** No official brand kit was supplied, so every value below was sampled from public sources on 27 Nov 2026 and must be replaced by the official kit when it arrives.

## Colours

| Token | Value | Source |
|---|---|---|
| `--brand-primary` | `#EF1400` | Official logo SVG (`https://superyou.in/cdn/shop/files/SVG_Logo.svg`) background fill `#EF1400`; also superyou.in CSS `--primary-color: #ef1400` and the most-used colour on the homepage. |
| `--brand-primary-strong` | `#C41000` | **Derived.** `#EF1400` on white is 4.4:1, just under AA for body text. This darker step (6.1:1) is used for text, links, active nav and primary buttons. |
| `--brand-secondary` | `#151515` | superyou.in computed text and dark-section colour `rgb(21,21,21)`. |
| `--brand-accent` | `#C8782D` | superyou.in computed colour `rgb(200,120,45)`. 3.4:1 on white, so it is used only for decoration (remark rule lines), never for text. |
| `--brand-tint` | `#FFF1EF` | superyou.in computed light red tint `rgb(255,241,239)`. |
| `--ink` | `#151515` | Same as secondary. |
| `--ink-muted` | `#5C5C5C` | **Derived.** The site's grey `#8A8A8A` fails AA (3.4:1); this is 6.7:1. |
| `--surface` / `--surface-alt` | `#FFFFFF` / `#F2F2F2` | superyou.in `--bg-color: #fff` and computed `rgb(242,242,242)`. |
| `--line` | `#E2E2E2` | Chosen neutral border. |

Placeholders for the official kit: primary `[HEX]`, secondary `[HEX]`, accent `[HEX]`.

### Semantic status colours

Chosen to stay clearly apart from the red-orange brand primary, so "lost" never reads as "brand". Every status is also shown with a text label and a glyph, never colour alone.

| Status | Text | Background | Contrast (text on bg) |
|---|---|---|---|
| On track / accepted | `#1E6B3F` | `#E4F3EA` | about 5.9:1 |
| At risk / partly accepted | `#8A5300` | `#FFF2D9` | about 5.8:1 |
| Lost | `#8B1E5B` | `#F8E6F0` | about 7.4:1 |
| Pending | `#1F4E99` | `#E6EEFA` | about 7.0:1 |
| Neutral | `#4A4A4A` | `#ECECEC` | about 7.5:1 |

The chart uses the same tokens (accepted green, pending blue, lost plum). The "Synthetic demo data" badge uses the at-risk pair.

Task 2 adds no new colours. "On track" uses the on-track pair with a → glyph. "At risk (late)" and "At risk (short)" use the at-risk pair with a ⚠ glyph and their full text label. The Cause Pareto bars use the lost token and the cumulative line uses ink. Confusion-matrix cells use on-track for correct and lost for errors, with the counts always shown as numbers.

## Typography

- **On superyou.in:** computed styles and CSS variables (`--font-heading-family`, `--font-body-family`) use **Helvetica Now Variable / Helvetica Now Display** at weights 400 to 800. Helvetica Now is a commercial Monotype family; it is not available to us under a web licence, so it is **not** used.
- **Substitution (Google Fonts):**
  - Headings: **Archivo** 800/900, a heavy, structured grotesque close to Helvetica Now Display's weight and width. (superyou.in itself also loads Archivo 700.)
  - Body: **Inter** 400 to 700, highly readable at small sizes with tabular figures for numbers.
- Usage: uppercase, extra-bold headings only for page titles, section titles and key labels. Body text in sentence case.

## Logo

- **TODO:** official logo file not supplied. The top bar shows a plain uppercase text wordmark, "SUPERYOU", in the heading font. It is deliberately not a redraw of the logo (no red box, no glyph outlines). Replace it in [`Layout.tsx`](frontend/src/components/Layout.tsx) when the file is provided.

## Voice and layout

- Short, direct labels: "Lost value", "See POs behind this", "Bridge balances: yes". No jokes or slang in data labels.
- Light theme, generous spacing, 14 px card radius, top bar with wordmark and a red rule, footer "Confidential: SuperYou data".
- No product, celebrity or personal photography.

## Accessibility

- AA contrast on all text pairs above; visible 3 px focus ring on every interactive element; skip link; keyboard-operable panel (Escape closes); radio/tab roles on toggles; the trend chart has a text alternative and its figures appear in the table below it.
- Layout tested down to tablet width (768 px); wide tables scroll horizontally inside their card.
