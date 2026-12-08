# DESIGN.md: design system

## 1. Concept: "spec sheet × sky"

The profile reads like a technical drawing or a product spec sheet that someone left in the sun.

- **From the banner:** off-white paper, sky-blue photo windows, chrome ribbons, black hairline frames, crop marks, a dot grid, barcode and glitch bars, film grain, small mono annotations, one bold lowercase wordmark ending in a period.
- **From the pfp:** periwinkle and lilac tones, and **the red crosshair over the eye**. That crosshair becomes the only "signal" element: a reticle that marks what matters (the wordmark, the busiest contribution day, the current build).
- **Restraint:** mostly ink and paper, sky blue as the working accent, lilac rarely, red at most twice per screen.

Reference points to study (for discipline, not to copy): Swiss/International style grids, Vercel and Linear product pages, technical datasheets, Teenage Engineering manuals.

## 2. Color

Seeds are in `design/tokens.json`, sampled from the images with k-means and HSV masks. Contrast is already computed against GitHub's canvases.

| Role | Light theme | Dark theme | Notes |
|---|---|---|---|
| Text primary | `#0B0B0B` | `#F2F2F2` | true greys |
| Text muted | `#6E6E6E` (5.10:1 on white) | `#A3A3A3` (7.50:1 on #0d1117, 5.90:1 dimmed) | |
| Hairline | `#D4D4D4` | `#484848` | 1px; was #2E2E2E, invisible on dimmed |
| Accent (text and UI) | `sky-600 #1963CB` (5.69:1) | `sky-400 #339AE6` (6.22:1, 4.89:1 dimmed) | |
| Accent (graphics only) | `sky-500 #2581DE`, `sky-deep #0E47AD` | `sky-300 #68C5F1` | non-text needs ≥ 3:1 |
| Tertiary (rare) | `lilac #7174B5` | `lilac-300 #B9BFDF` | from hair |
| Signal (reticle) | `#D93A3F` (4.54:1) | `#FF5A5F` (6.20:1) | red tuned up from sampled `#CA5B5D` (JPEG-softened) |
| Paper surface (hero only) | `#F7F7F7` | `#F7F7F7` | the hero stays a paper sheet in both themes, framed by a hairline |

Rules:
- Cards and sections use **transparent backgrounds** so they sit on every GitHub theme. Structure comes from hairlines and spacing, not filled boxes.
- Contribution visuals use a 5-step ramp: `#E5E5E5 → #9CCBF2 → #3D8FE5 → #1963CB → #0E47AD` (light) and `#333333 → #0E3A80 → #2273DB → #339AE6 → #8FD3F7` (dark). Steps 2-4 pass 3:1 on every canvas (`scripts/contrast.py`); tuned 2026-12-08.
- `scripts/contrast.py` (you write it) checks every text/background pair in tokens against white, `#0d1117` and the dimmed canvas. Build fails below 4.5:1 for text, or 3:1 for large text and UI marks.

## 3. Typography

All type is **outlined** at build time (`scripts/textpath.py`). That means any OFL font works, metrics match exactly everywhere, and there's no font-loading risk.

- **Display (wordmark, section numbers):** test `Inter Display` (ExtraBold 800, tested here and close to the banner's neo-grotesk), `Hanken Grotesk`, `Schibsted Grotesk`. Lowercase, tracking −0.04 em at 72-96 px, −0.02 em at 28-44 px. The wordmark ends in a period: `luciotd.`
- **Mono (labels, data, annotations):** test `Geist Mono`, `JetBrains Mono`, `Commit Mono`. Labels in UPPERCASE at 10-11 px with +0.08 em tracking. Data at 13-16 px with tabular figures (`features={"tnum": True}`).
- **Body text** stays real Markdown (GitHub's system font). Don't fight it; keep it short.
- Scale (px): `10 · 11 · 13 · 16 · 20 · 28 · 44 · 72 · 96`. Two families max.
- Export a specimen sheet (`design/type-specimens.png`) for CHECKPOINT 2.

## 4. Layout

- Canvas width **846** (measured 2026-12-08; was 830). Outer margin inside SVGs 24. Grid: 12 columns, 16 gutter, 8 px baseline unit.
- Rasters exported at 2x (`1692` wide), displayed with `width="846"`. The prepared hero crop is 1660 wide: re-export it at 1692 from the source crop box (1798 px wide, so no upscaling).
- Vertical rhythm between README sections: one consistent spacer (a 1-px-tall transparent SVG or a section-header SVG with built-in top padding). No stacked `<br>`.
- Section header pattern: `01 / NOW` in mono caps at left, a hairline to the right edge, and a tiny index (`REV 26.12`) at the far right.

## 5. Motif kit (`design/motifs.svg`, built once)

- Crop-mark corners (8 px arms, 1 px).
- Hairline frames (1 px, never rounded).
- Dot grid (16 px pitch, 0.8 px dots, 12-20% opacity).
- Barcode strip, generated from a real string (repo name or commit SHA) with a Code 128 encoder, so it's a real barcode, not noise.
- Glitch block bar (3-5 offset rectangles).
- Reticle: from the pfp's crosshair. Thin cross with a gap at center, small corner brackets, `signal` color.
- Film grain: **static** pre-rendered noise texture, low opacity, only on the hero (never animated).
- Mono annotations: `NL`, `REV 2026.12`, `BUILD a1b2c3d` (real short SHA). No city, no coordinates (Lucio, 2026-12-08).

## 6. Motion

- **One hero moment.** Everything else is still or very subtle. The page is calm after about 3 s.
- Entrance easing `cubic-bezier(0.2, 0.8, 0.2, 1)`, 400-700 ms, staggered 40-80 ms. Loops: linear, at least 6 s, low amplitude, at most 2 looping elements on screen.
- Animate only `transform`, `opacity`, `stroke-dashoffset` and `clip-path`. No bouncing, shaking or spinning.
- **Hero sequence (target 2.4 s total):** hairlines draw → crop marks snap in → wordmark mask-wipes left to right → mono annotations type in (stepped clip) → reticle slides onto a point in the photo, overshoots 2 px, settles → barcode ticks once.
- **Counters:** odometer-style digit reels (each digit is a vertical strip of 0-9 that `translateY`s to its value with stepped timing). This works in `<img>` without JS.
- **Typing line:** stepped `clip-path` or `width` reveal over outlined text, with a blinking block cursor (1 s, `steps(1)`).
- **Reduced motion:** every animated SVG wraps motion in `@media (prefers-reduced-motion: no-preference)`. Default state = final composed frame, so reduced-motion users and still screenshots see the finished design.

## 7. Imagery rules

- Hero photo: `assets/prepared/hero-crop@2x.jpg` (crop box `250,560,2048,1152` of the original). This window contains **no foreign text** (no wordmark, no lyrics, no signature). Keep it that way if you re-crop.
- The crop's left third is mostly paper, which is the natural place for the wordmark and annotation column.
- Avatar: 500×500 from the original 553×553. Don't upscale beyond source; don't recolor. The watermark sits at the bottom edge and is largely outside the circular crop. Leave it.
- Credit both artworks in the footer.

## 8. Anti-slop list (banned)

"Hi there 👋" · emoji in headers · badge walls (shields rows) · trophy cards · visitor counters · rainbow or purple-blue gradients · glassmorphism · neon glow · rounded cards with drop shadows · "Full Stack Developer | Coffee Lover" lines · logo-soup skill grids · fake percentages or skill bars · GIF stickers · quotes of the day · random emoji bullets · centered everything · more than one typing animation · Comic or handwriting fonts · default green anything.

Test: if a section would look the same on 10,000 other profiles, cut it or redesign it.
