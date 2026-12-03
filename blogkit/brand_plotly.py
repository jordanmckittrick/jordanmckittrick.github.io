
"""The blog's Plotly plot brand, as a registered template.

Importing this module registers the "blog" template and makes
"plotly_white+blog" the default, so every figure built afterwards inherits
the brand's font, ink, background, gridlines, and categorical colourway
without repeating styling. The per-trace *semantic* colours (hero = the
quantity you keep, etc.) are still set explicitly in each figure and are
exported here so there is a single source of truth.

The page (via _brand.yml or your theme SCSS) must load the actual font;
this template only names it. Baskerville is a system font on Apple devices,
with Libre Baskerville as the web fallback the page should load elsewhere.

---------------------------------------------------------------------------
 COLOUR LOGIC  --  why each series gets the colour it does

 Two independent axes, never conflated:
   * HUE encodes MEANING.  Change hue only when the meaning changes.
   * VALUE / OPACITY / WEIGHT encode HIERARCHY (foreground vs background).
     Separate "important" from "supporting" WITHIN one hue, not with a new hue.

 Palette (from blogkit.brand_plotly):

   HERO  periwinkle   The protagonist: the honest / kept / true quantity
                      (geometric growth, median, the compounded value, the
                      main series of a panel). Also the DEFAULT for any lone
                      important curve. A protagonist that must sit on top of a
                      periwinkle cloud goes in a DEEPER shade of the same
                      family, so it reads as foreground without a foreign hue.

   SECONDARY  lime    ONLY the optimistic, overstating sibling of a
                      periwinkle quantity, or an upper bound shown in contrast
                      to it (arithmetic return; the growth-rate ceiling).
                      Reach for lime BECAUSE you are pairing it against
                      periwinkle -- never as a generic "second colour". No
                      overstated sibling in the figure => no lime.

   ACCENT  orange     "Look here." Optima, marked points, threshold crossings.
                      Always punctuation, never a whole series.

   LABEL / INK greys  Recede. Raw data clouds that belong in the background,
                      reference lines, and minor series with no semantic role.
                      Demote the hero's cloud to grey when the hero must pop.

 Deciding test for a multi-series figure:
   Is it a TRUE-vs-OVERSTATED (or real-vs-bound) pair?
     yes -> periwinkle = the true one, lime = the overstated one (hue contrast).
     no  -> it is a HIERARCHY, not a contrast: ONE hue, separated by
            value / opacity / weight; push any minor series to neutral grey.

---------------------------------------------------------------------------
---------------------------------------------------------------------------
 DARK MODE  --  scaffolding roles and the "blog_dark" template

 On the site's dark page (#222, white text) a figure keeps its data colours
 exactly (HERO, SECONDARY, ACCENT, at whatever alpha) and swaps its scaffolding:
 each scaffolding colour is a ROLE with a light and a dark value, the dark one
 chosen to have the light one's WCAG contrast against the page (on #fff, then
 on #222) within 5%, as a neutral grey. Ink and black, which nothing on #222 can
 match, take the page's own text colour.

 Two things carry the dark values to a figure:
   * the "blog_dark" template, a set of overrides layered on the figure's own
     template in dark mode: the page colours, the text, the axes, and the
     plotly_white defaults the figures lean on (arrows, the hover box's
     border, the spike line, the mode bar);
   * the roles themselves: a figure that colours a shape, trace or annotation
     with a role's light value gets the role's dark value in dark mode with
     no code of its own (blogkit.plotly_html finds them). A figure passes any
     roles of its own, for colours only it uses, to page_figure.
---------------------------------------------------------------------------
"""
from typing import NamedTuple

import plotly.graph_objects as go
import plotly.io as pio

# --- Typography (named here, loaded by the page) ---
FONT = "Baskerville, 'Libre Baskerville', Georgia, serif"

# --- Neutrals: near-black ink, a quiet grey ramp, white paper ---
INK = "#1c1c22"     # titles / primary text
LABEL = "#5b5f66"   # axis labels & ticks (recede below titles)
GRID = "#e9ebef"    # gridlines that whisper
PAPER = "#ffffff"

# --- Semantic accent colourway (import these into plot functions) ---
HERO = "#7575f7"                    # periwinkle: primary; "attainable reality"
SECONDARY = "#84cc16"               # lime: secondary; "unattainable"
ACCENT = "#f4511e"                  # orange: "look here"
HERMES = "#1e3a8a"                  # navy: semantically neutral, but coloured
LAPIS = "#3730a3"                   # a darker variant of periwinkle


def with_alpha(color: str, alpha: float) -> str:
    """Return ``color`` as an ``rgba(...)`` string at the given ``alpha``.

    Accepts either a hex string (``"#rrggbb"``) or an existing
    ``"rgb(...)"``/``"rgba(...)"`` string, so it works on every colour this
    module exports (all are hex).
    """
    c = color.strip()
    if c.startswith("#"):
        c = c.lstrip("#")
        r, g, b = (int(c[i:i + 2], 16) for i in (0, 2, 4))
    elif c.startswith("rgb"):
        r, g, b = (float(v) for v in c[c.index("(") + 1:c.index(")")].split(",")[:3])
    else:
        raise ValueError(f"Unrecognized color format: {color!r}")
    return f"rgba({r:.0f}, {g:.0f}, {b:.0f}, {alpha})"

_axis = dict(
    gridcolor=GRID, zerolinecolor=GRID, linecolor=LABEL,
    tickfont=dict(color=LABEL), title=dict(font=dict(color=LABEL)),
)

pio.templates["blog"] = go.layout.Template(
    layout=dict(
        font=dict(family=FONT, size=14, color=INK),
        title=dict(font=dict(family=FONT, size=18, color=INK)),
        paper_bgcolor=PAPER,
        plot_bgcolor=PAPER,
        colorway=[HERO, SECONDARY, ACCENT],
        xaxis=_axis,
        yaxis=_axis,
        legend=dict(font=dict(color=INK)),
    )
)

# Layer the brand on top of plotly_white's sensible base.
pio.templates.default = "plotly_white+blog"


# --------------------------------------------------------------------------- #
#  Dark mode: scaffolding roles
# --------------------------------------------------------------------------- #
class Role(NamedTuple):
    """A scaffolding colour: its value on the light page and on the dark one.

    Use ``role.light`` where the figure is built; ``role.dark`` takes its place
    in dark mode (see the module docstring).
    """
    light: str
    dark: str


# The dark page (darkly, layered by theme/dark.scss): its background and text.
DARK_PAPER = "#222222"
DARK_INK = "#ffffff"

# Contrast on #fff -> on #222, composited in 8 bits per channel as the browser
# paints it. The light values are the exact strings the figures used before
# dark mode, so light mode is unchanged.
TEXT = Role(INK, DARK_INK)                          # titles, annotation and hover text: 16.95 -> 15.91 (the most #222 allows)
MUTED_TEXT = Role(LABEL, "#a5a5a5")                 # tick labels, axis titles, axis lines: 6.42 -> 6.46
GRIDLINE = Role(GRID, "#303030")                    # gridlines and zero lines: 1.19 -> 1.21
BACKGROUND = Role(PAPER, DARK_PAPER)                # paper and plot area: the page's own
STRONG = Role("black", DARK_INK)                    # a reference line drawn at full strength: 21.0 -> 15.91
REFERENCE_LINE = Role(with_alpha(INK, 0.55), "#7d7d7d")     # break-even and the like: 3.83 -> 3.87
GUIDE_LINE = Role(with_alpha(LABEL, 0.7), "#717171")        # a dotted guide (the 50% line): 3.24 -> 3.26
SPIKE_LINE = Role(with_alpha(LABEL, 0.6), "#636363")        # the cursor's spike line: 2.65 -> 2.65
# One of hundreds of overlapping faint paths. Its look comes from the overlap:
# n paths at alpha a reach 1 - (1 - a)^n. The dark value is matched by eye, in
# perceived lightness (CIELAB L* above the background): at 1, 5, 20 and 50
# overlaps it steps 3.4, 14.7, 39.0, 54.3 on #222 against 3.4, 15.1, 41.4, 56.9
# on #fff. Its WCAG contrast runs higher where paths pile up (1.09, 1.58, 3.84,
# 6.42 on #222 against 1.09, 1.48, 3.32, 5.77 on #fff). Alpha 0.041 matched the
# contrast instead, but the sparse paths outside the band read fainter than in
# light mode.
FAINT_PATH = Role(with_alpha(LABEL, 0.06), with_alpha("#aab0b7", 0.05))
# A label's backing over busy lines (sheer), and a callout's box (all but opaque).
LABEL_BACKING = Role("rgba(255, 255, 255, 0.72)", with_alpha(DARK_PAPER, 0.72))
CALLOUT_BACKING = Role("rgba(255, 255, 255, 0.95)", with_alpha(DARK_PAPER, 0.95))
CALLOUT_BORDER = Role("rgba(120, 120, 120, 0.4)", "#454545")  # 1.66 -> 1.66

# plotly_white's and plotly.js's own scaffolding, which the figures inherit
# rather than set: reached through the dark template below.
ARROW = Role("#2a3f5f", "#d3d3d3")                  # annotation arrows (and shapes given no colour): 10.63 -> 10.63
PLOTLY_LINE = Role("#444444", "#cacaca")            # the hover box's border, a spike line given no colour: 9.74 -> 9.71
MODEBAR_ICON = Role(with_alpha("#444444", 0.3), "#464646")      # 1.69 -> 1.69
MODEBAR_ACTIVE = Role(with_alpha("#444444", 0.7), "#838383")    # 4.17 -> 4.20

#: Every role a figure may colour something with directly. blogkit.plotly_html
#: maps each one's light value to its dark value in dark mode.
ROLES = (TEXT, MUTED_TEXT, GRIDLINE, BACKGROUND, STRONG, REFERENCE_LINE, GUIDE_LINE,
         SPIKE_LINE, FAINT_PATH, LABEL_BACKING, CALLOUT_BACKING, CALLOUT_BORDER)
assert len({r.light for r in ROLES}) == len(ROLES), "two roles share a light value"

_dark_axis = dict(
    gridcolor=GRIDLINE.dark, zerolinecolor=GRIDLINE.dark, linecolor=MUTED_TEXT.dark,
    tickfont=dict(color=MUTED_TEXT.dark), title=dict(font=dict(color=MUTED_TEXT.dark)),
    spikecolor=PLOTLY_LINE.dark,
)

#: Dark mode's overrides, layered on a figure's own template ("plotly_white+blog")
#: when the page is dark. Only colours: nothing here moves or resizes anything.
pio.templates["blog_dark"] = go.layout.Template(
    layout=dict(
        font=dict(color=TEXT.dark),
        title=dict(font=dict(color=TEXT.dark)),
        legend=dict(font=dict(color=TEXT.dark)),
        paper_bgcolor=BACKGROUND.dark,
        plot_bgcolor=BACKGROUND.dark,
        xaxis=_dark_axis,
        yaxis=_dark_axis,
        annotationdefaults=dict(arrowcolor=ARROW.dark),
        shapedefaults=dict(line=dict(color=ARROW.dark)),
        hoverlabel=dict(bordercolor=PLOTLY_LINE.dark),
        modebar=dict(bgcolor=with_alpha(DARK_PAPER, 0.5), color=MODEBAR_ICON.dark,
                     activecolor=MODEBAR_ACTIVE.dark),
    )
)