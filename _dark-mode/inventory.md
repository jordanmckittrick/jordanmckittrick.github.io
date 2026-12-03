# Dark mode, stage 1: colour inventory

Every colour literal in the code that draws published pages (post 1, Stranded,
the landing page, the listing pages, About, Recommendations), as of the working
tree on 2026-11-30. Line numbers are the working tree's, except post 1's,
which were updated on 2026-12-03 for Jordan's revision (see "Post 1 after the
revision" at the end). Figures are named by label: their numbers changed.

Contrast is WCAG 2, with each colour composited onto its background in 8 bits
per channel, as the browser does. "Grey target" is the neutral grey on #222
nearest the light-mode contrast on #fff (the brief's rule; ±5%).

**Path** says how dark mode will reach the colour:

* **T**: through the template. It is set in blogkit's `"blog"` template (or is a
  plotly_white default the template inherits), so a dark template reaches it.
* **F**: needs a per-figure dark value. It is set inside one figure's builder,
  where a template can't reach it.
* **C**: site-wide CSS (theme SCSS, styles.css, a page's inline style), or a
  Bootstrap variable that already follows the mode.
* **keep**: a data colour. It stays exactly as it is.

**Table** says whether Jordan's table covers it: ✓ listed; ✗ missing; "rule"
means covered by the stated rule (ink text takes the page's text colour; data
colours stay), though not listed as an element.

## blogkit/brand_plotly.py

| line | colour | what it colours | kind | path | table |
|---|---|---|---|---|---|
| 61 | INK `#1c1c22` | figure text: layout font (98), title font (99), legend font (105); every annotation without its own colour, such as post 1's callout text | scaffolding | T | ✓ figure text, ink (16.95 → page text, 15.91) |
| 62 | LABEL `#5b5f66` | tick text and axis titles (93); axis lines (92), drawn only where a figure turns `showline` on | scaffolding | T | ✓ tick text (6.42 → `#a5a5a5`, 6.46) |
| 63 | GRID `#e9ebef` | gridlines and zero lines (92) | scaffolding | T | ✓ (1.19 → `#303030`) |
| 64 | PAPER `#ffffff` | paper and plot background (100–101). Also imported by the simplex; see below | scaffolding | T | ✓ (the page's own background) |
| 67 | HERO `#7575f7` | colorway (102); every periwinkle trace | data | keep | ✓ |
| 68 | SECONDARY `#84cc16` | colorway; every lime trace | data | keep | ✓ |
| 69 | ACCENT `#f4511e` | colorway; the stars and the simplex's p | data | keep | ✓ |
| 70 | HERMES `#1e3a8a` | the simplex's contours and contour labels, through alpha (simplex 286) | scaffolding, hue kept | F | ✓ |
| 71 | LAPIS `#3730a3` | nothing: not used on any page | — | — | n/a |

`blogkit/plotly_html.py` and `blogkit/__init__.py` have no colour literals.

### Plotly defaults the figures inherit (no literal in our code)

These come from `plotly_white` or Plotly itself, under the `blog` template. A
dark template has to set each of them.

| colour | what it colours | on #fff | grey target on #222 | path | table |
|---|---|---|---|---|---|
| `#2a3f5f` | annotation arrows (post 1's callouts in the arithmetic-vs-geometric figure) | 10.63 | `#d3d3d3` (10.63) | T | ✗ |
| `#444` | the unified hover box's border | 9.74 | `#cacaca` (9.71) | T | ✗ |
| derived from the trace | the closest-hover box in the growth-convergence figure: Plotly fills it with the trace's colour and picks black or white text | — | — | T | ✗ (checked in stage 2) |
| `rgba(68,68,68,0.3)` | mode bar icons (desktop only: hidden on touch and under 576 px) | 1.69 | `#464646` (1.69) | T | ✗ |
| `rgba(68,68,68,0.7)` | mode bar icon, hovered or active | 4.17 | `#838383` (4.20) | T | ✗ |
| `rgba(255,255,255,0.5)` | mode bar background | — | page background at 0.5 | T | ✗ |
| page background | the spike line's backing stroke, drawn under the spike | — | page background | T | ✗ |

## posts/shannons-demon/plotting_functions.py

Line numbers are HEAD's (6753713), after the revision. `create_wealth_plot`
draws both wealth figures, `fig-risky_wealth` and `fig-optimal_crp_wealth`.

| line | colour | what it colours | kind | path | table |
|---|---|---|---|---|---|
| 41 | `rgba(255,255,255,0.72)` (`_LABEL_SCRIM`) | backing box under the two asymptote labels, `fig-growth_convergence` (used at 566) | scaffolding | F | ✓ annotation backing, 0.72 |
| 117–118, 147 | LABEL at 0.06, 0.6 px | the spaghetti: 300 faint paths in both wealth figures (289) and both `fig-growth_convergence` panels (433) | scaffolding | F (colour and alpha change together) | ✓ special case (`#aab0b7` at 0.041) |
| 168–169, 185 | HERO at 0.13 | the 95% band (both wealth figures, both growth-convergence panels) | data | keep | ✓ stays (1.16 → 1.18) |
| 199, 206 | HERO | fraction-above-break-even line, lower panel of both wealth figures | data | keep | rule |
| 214 | LABEL at 0.7, dotted | the 50% guide, lower panel of both wealth figures | scaffolding | F | ✓ slate at 70% (3.24 → `#717171`) |
| 223 | LABEL at 0.6, dotted | the vertical spike line under the cursor (both wealth figures, 374, and `fig-no_loss_probability`, 706) | scaffolding | F (or T, if it moves into the template) | ✗ 2.65 → `#636363` (2.65) |
| 294, 300 | HERO, SECONDARY | median and mean lines, both wealth figures | data | keep | rule |
| 329–330 | HERO, SECONDARY | the "Median" and "Mean" direct labels (text in the data colour) | data | keep | rule. Periwinkle text is 3.72 in light and 4.28 in dark, so it isn't flagged |
| 348 | INK at 0.55, dashed | break-even line, both wealth figures | scaffolding | F | ✓ ink at 55% (3.83 → `#7d7d7d`) |
| 437 | INK at 0.55, dashed | break-even line, growth-convergence panels | scaffolding | F | ✓ |
| 439 | HERO | asymptote line | data | keep | rule |
| 565 | HERO | asymptote label text | data | keep | rule |
| 585 | INK | growth-convergence title. A literal that repeats the template's value; dropping it would let the template reach it | scaffolding | F (T once dropped) | ✓ figure text, ink |
| 595 | HERO in `layout.meta.hero` | the linked hover's lit path (read by post 1's script, index.qmd 387) | data | keep | rule |
| 649, 654 | SECONDARY, HERO | Chernoff bound and exact probability lines, `fig-no_loss_probability` | data | keep | rule |
| 676–677 | HERO, SECONDARY | their direct labels | data | keep | rule |
| 720 | `rgba(235,236,245,1.0)` (`_DRAG_FILL`) | the opaque "drag" band between ceiling and growth rate (877), `fig-arithmetic_vs_geometric` | scaffolding | F | ✓ the arithmetic-vs-geometric opaque band (1.18 → `#2f2f2f`, tinted) |
| 721 | `#555a61` (`_DRAG_LABEL`) | the "drag" annotation text (938) | scaffolding | F | ✓ annotation text (6.95 → `#acacac`) |
| 722 | `#aab0b7` (`_GUIDE`) | the f* vertical guide (966) | scaffolding | F | ✓ the arithmetic-vs-geometric lines (2.19 → `#575757`) |
| 723 | `rgba(255,255,255,0.95)` (`_CALLOUT_BG`) | callout boxes (861, 927, 957) | scaffolding | F | ✓ annotation backing, 0.95 |
| 724 | `rgba(120,120,120,0.4)` (`_CALLOUT_BORDER`) | callout box borders (862, 928, 957) | scaffolding | F | ✗ 1.66 → `#454545` (1.66) |
| 818–841, 882–906 | HERO, SECONDARY | the arithmetic/geometric and ceiling/growth curves and their direct labels | data | keep | rule |
| 843 | `black`, dashed | the y = 1 line, upper arithmetic-vs-geometric panel | scaffolding | F | ✓ the arithmetic-vs-geometric black traces and shapes (21.0 → page text) |
| 847, 912 | ACCENT | the f* stars | data | keep | rule |
| 908 | `black`, dashed | the y = 0 line, lower panel | scaffolding | F | ✓ |
| 949 | `black` | the × markers where growth crosses zero | scaffolding | F | ✓ |

Callout text has no colour of its own, so it takes the template's INK (T, ✓).
Callout arrows take plotly_white's `#2a3f5f` (listed above, ✗).

## posts/shannons-demon/make_wealth_tree.py and wealth_tree.svg

Not in the brief's file list, but it draws a published figure
(`fig-wealth_tree`). The SVG is committed and shown as an `<img>`, so neither CSS
nor a Plotly template reaches it: dark mode needs either a second SVG (swapped
by the mode) or an SVG that reads the mode itself.

| line | colour | what it colours | kind | path | table |
|---|---|---|---|---|---|
| 26, 32 | INK `#1c1c22` | the math labels (rendered by matplotlib into embedded SVGs) | scaffolding | F (image) | ✗ |
| 27, 76, 89–91 | HERO `#7575f7` | every node and edge | data | keep | ✗ |
| 28 | `#5b5f66` (GREY, a copy of LABEL) | words and the axis | scaffolding | F (image) | ✗ (6.42 → `#a5a5a5`) |
| 73 | `#ffffff` | the background rectangle: a white box on the dark page today | scaffolding | F (image) | ✗ |
| 88 | `#ffffff` | the white rings round the nodes | scaffolding | F (image) | ✗ (→ page background) |

## posts/stranded/simplex_figure.py

| line | colour | what it colours | kind | path | table |
|---|---|---|---|---|---|
| 283 | ACCENT (`_P_COLOR`) | the p marker | data | keep | rule |
| 284 | HERO (`_QSTAR_COLOR`) | the q* marker | data | keep | rule |
| 285 | SECONDARY (`_UNATTAIN`) | the q̃ and m̃ markers | data | keep | rule |
| 286, 295–296, 573 | HERMES at 0.40 and 0.70 | contours: faint and tangent | scaffolding, hue kept | F | ✓ (2.16 and 4.50 → lighter blue) |
| 297–298, 706 | HERMES at 0.60 and 0.85 | contour labels: plain and tangent | scaffolding, hue kept | F | ✓ (3.46 and 6.79 at 8 bits; 6.83 unrounded) |
| 287, 627, 629–630 | INK (`_NEUTRAL`) | the Q line and the two M_w* segments | scaffolding | F | ✗ lines in ink (16.95 → page text) |
| 287, 744 | INK | the moving q and m markers | scaffolding | F | ✗ markers in ink (→ page text) |
| 287, 713, 715 | INK | the line labels Q and M_w* | scaffolding | F | rule (ink text) |
| 288, 589 | INK at 0.35 (`_SCAFFOLD`) | the triangle outline | scaffolding | F | ✓ (2.17 → `#565656`) |
| 288, 617–619 | INK at 0.35, dashed and dotted | the legs from p to q*, m and q | scaffolding | F | ✗ same colour as the outline (→ `#565656`) |
| 731, 745 | PAPER, 1.5 px | the white ring round every marker | scaffolding | F | ✗ (→ page background) |
| 761–775 | INK | the point labels p, q*, q̃, m̃, q, m | scaffolding | F | rule (ink text) |
| 785–791 | LABEL `#5b5f66` | the vertex labels δ₁, δ₂, δ₃ | scaffolding | F | ✗ the brief says ink; they are LABEL (6.42 → `#a5a5a5`) |
| 864 | PAPER | paper and plot background | scaffolding | F | ✓ |
| 866 | PAPER | hover box background | scaffolding | F | ✓ hover boxes |
| 866 | INK at 0.35 | hover box border | scaffolding | F | ✗ (2.17 → `#565656`) |
| 867 | INK | hover text | scaffolding | F | ✓ hover boxes |
| 1035, 1046–1049 | PAPER via `--sx-paper` (fallback `#fff`) | the text-shadow halo on every overlay label | scaffolding | F (CSS variable) | ✓ |
| 1053 | PAPER | contour-label background | scaffolding | F | ✓ hard-coded white |
| 1060 | INK at 0.35 | readout border | scaffolding | F | ✗ same as the outline |
| 1060 | PAPER, INK | readout background and text | scaffolding | F | ✓ |
| 1076 | `var(--bs-border-color, #cfd3d8)` | the slider track. It follows the theme variable, which is `#dee2e6` in both modes: 1.30 on #fff, 12.22 on #222 | scaffolding | C, or F to pin it | ✗ (1.30 → `#353535`) |
| 1082, 1084 | `var(--bs-body-color)` and `var(--bs-body-bg)` | the slider thumb (q's ink dot) and its ring | scaffolding | C (already follows the mode) | rule |
| 1087 | `var(--bs-body-bg)` | the landmark ticks' rings | scaffolding | C (already follows) | rule |
| 1089 | `#84cc16` | the q̃ landmark tick: a literal copy of SECONDARY | data | keep | ✓ |
| 1090 | `#7575f7` | the q* landmark tick: a literal copy of HERO | data | keep | ✓ |
| 1098 | `var(--bs-body-color, #1f2328)` | the slider's landmark labels (white in dark, with the white halo: "smeared") | scaffolding | C, halo F | ✓ |
| 1104 | INK | the slider-thumb label q: ink on the page, 1.07:1 in dark today | scaffolding | F | ✗ in the table (named in stage 3) |
| 1108 | `var(--bs-body-color, #1f2328)` | the slider's Q label | scaffolding | C (already follows) | rule |

Line 1250 (`el.style.color = spec.color`) applies the colours above to the
overlay labels; it adds no literal.

## Site CSS, theme and pages

| file:line | colour | what it colours | kind | path | table |
|---|---|---|---|---|---|
| index.qmd:22 | `#5b5f66` (inline style) | the landing-page caption: 2.48:1 on #222 | scaffolding | C (stage 4) | ✓ (6.42 → `#a5a5a5`) |
| styles.css:234 | `var(--bs-secondary-color, #555)` | epigraph attribution | page text | C (already follows) | n/a |
| ratings.css:5 | `#639922` | "green" difficulty marks, Recommendations | meaningful hue | C | ✗ 3.44 on #fff, 4.63 on #222: higher in dark, no change needed |
| ratings.css:6 | `#378ADD` | "blue" difficulty marks | meaningful hue | C | ✗ 3.59 → 4.43: higher in dark, no change needed |
| ratings.css:7 | `var(--bs-body-color)` | "black" difficulty marks | page text | C (already follows) | n/a |
| theme/light.scss:4–13 | `#1e3a8a`, `#1f2328` | primary, links, body text, navbar links (light only) | page | C | n/a |
| theme/light.scss:17 | `#e8e8e8` | navbar bottom border (softened to `$gray-700` in dark.scss:15) | page | C | n/a |
| theme/dark.scss:6, 7, 10 | `#a5b4fc`, `#6fb1d6`, `#222` | primary, links, navbar background (dark only) | page | C | n/a |
| _brand.yml:10–17 | the brand palette, ink, `#ffffff` background | Quarto's brand (light theme). The same values are repeated in brand_plotly.py | page | C | n/a |
| _quarto.yml:35 | `#ffffff` | navbar background (overridden in dark by dark.scss:10) | page | C | n/a |

`theme/fonts.scss` and `theme/listing.scss` have no colour literals (listing.scss
mentions `#6c757d` in a comment). The other inline styles in index.qmd (lines
10–21) set no colour. Post 1's and Stranded's .qmd files have no colour literals;
post 1's linked-hover script reads its colour from `layout.meta`. Theme colours
with no literal in our code, measured on the pages: figure captions are `#576270`
in light and `#bfbfbf` in dark (Quarto's theme).

## Drafts (report only)

`draft: true`: a-coordinate-system-for-your-beliefs, caged-in, hic-sunt-dracones,
money-for-nothing, the-more-the-merrier, you-cant-bet-on-china. Only the China
post has colour literals; the full list is in `drafts.txt` beside this file.

* `posts/you-cant-bet-on-china/china_figure.py`: 131 lines. It already handles
  dark mode its own way: a transparent plot background, ink and navy read back
  from the page, a lighter navy for dark mode (`_CONTEXT_DARK`, `#a3b4e6`), and
  a `light=` dict of its scaffolding values (around line 2707), plus the
  colours of a matplotlib pacing chart.
* `posts/you-cant-bet-on-china/_scroll_viewer.qmd`: 11 (dark overlay controls:
  `#1a1a1a`, translucent black and white, a `#4a90e2` focus ring).
* `posts/you-cant-bet-on-china/index.qmd`: 2, neither a colour (the words
  "black", "white" and "grey" in prose and a caption).

## Post 1 after the revision (2026-12-03)

Rerun of the scan and the contrast report against HEAD (6753713, which has
Jordan's revision cd0ff96), on a fresh full render (`_layout/s1b-harness-before`
against stage 1's `_layout/s1-harness`).

* **Colour literals: none new, none gone.** Lines moved: -1 from line 37 on
  (the unused `_LN2` constant went) and -2 after the arithmetic-vs-geometric
  figure's bits-to-nats change. The table above has HEAD's line numbers.
* **Figures are named by label.** The order is now `fig-van_gogh`,
  `fig-fallen_angel`, `fig-wealth_tree`, `fig-risky_wealth`, `fig-moran`,
  `fig-woman`, `fig-optimal_crp_wealth`, `fig-growth_convergence`,
  `tbl-growth_ledger`, `fig-arithmetic_vs_geometric`, and
  `fig-no_loss_probability` (now in the appendix).
* **New: `tbl-growth_ledger`,** a Markdown table built by a code cell. It has no
  colour of its own: Bootstrap's table styles follow the mode. Its caption is
  the theme's caption colour, `#576270` on `#fff` (6.20) and `#bfbfbf` on
  `#222` (8.65), as for every figure caption. No dark target needed. (The
  harness lists it as `figure-1`, the id Quarto gives its float.)
* **Changed: `fig-arithmetic_vs_geometric`** draws one more tick label and one
  more gridline (the lower axis is now in nats). The colours are the ones
  already listed: tick text `#5b5f66` → `#a5a5a5`, gridlines `#e9ebef` →
  `#303030`.
* Every other row of the contrast report (115 of them) is unchanged in colour,
  background, widths and count.
