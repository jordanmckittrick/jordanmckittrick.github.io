"""Figure builders for the Shannon's-demon post.

All colour comes from the brand module (``blogkit.brand_plotly``), which also
registers the default Plotly template, so nothing here hard-codes a hex value:

    HERO       periwinkle  -- the quantity you keep (growth rate / median),
                             its 95% band, and the fraction above break-even
    SECONDARY  lime        -- its Jensen-overstating sibling (empirical mean /
                             mirage growth rate), shown only in contrast to
                             periwinkle
    ACCENT     orange      -- optima and "look here" marks (never a whole series)
    roles                  -- the scaffolding (text, guides, reference lines, the
                             data cloud, label backings), each a light value and
                             a dark one (``brand_plotly.Role``)

A figure uses a role's ``.light`` where it is built; in dark mode
``blogkit.plotly_html`` swaps in its ``.dark``. The data colours are the same in
both modes. Colours only one figure uses are roles of that figure's own, defined
next to it and passed to ``page_figure`` with ``roles=``.

The two Monte-Carlo figures (wealth, growth-rate convergence) share a skeleton
-- faint spaghetti under a percentile band, across stacked panels on a common
period axis -- so that structure lives in the small private helpers at the top.
The wealth figure alone adds a lower "fraction of paths above break-even" panel.

Every ``create_*`` builder takes ``alt=``: the cell's ``fig-alt``, read back
with :func:`fig_alt`. Quarto puts ``fig-alt`` only on images, so for these
HTML figures it is carried as ``role="img"`` plus ``aria-label`` instead. Each
builder returns its figure through ``blogkit.plotly_html.page_figure``, which
writes the figure's HTML itself: plotly.js once per page, and no MathJax 2.
"""

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import scipy.optimize as opt

from coin_flip_with_riskless_asset_model import CoinFlipWithRisklessAssetModel

from blogkit.brand_plotly import (
    HERO, SECONDARY, ACCENT, Role, with_alpha,
    TEXT, MUTED_TEXT, STRONG, REFERENCE_LINE, GUIDE_LINE, SPIKE_LINE, FAINT_PATH,
    LABEL_BACKING,
)
from blogkit.plotly_html import fig_alt, page_figure  # noqa: F401  (fig_alt: the post imports it from here)

GOLDEN_RATIO = (1 + np.sqrt(5)) / 2

# Part-opaque paper (white, or the dark page in dark mode), for a label that has
# to sit on top of the spaghetti cloud: enough to lift the text off the lines,
# sheer enough to still read as one of them underneath.
_LABEL_SCRIM = LABEL_BACKING.light


# --------------------------------------------------------------------------- #
#  Numbers in on-figure text
# --------------------------------------------------------------------------- #
MINUS = "\u2212"


def fmt_signed(x: float, places: int) -> str:
    """``x`` to ``places`` decimals, with a true minus sign (U+2212) if negative.

    Python writes a negative number with an ASCII hyphen-minus, which sets as a
    hyphen: shorter and higher than a minus, and narrower than the digits.
    plotly.js already sets its own axis tick labels with U+2212, so a label
    written with this matches the axis beside it.
    """
    return f"{x:.{places}f}".replace("-", MINUS)


# Hover readouts follow the same rule. A bare %{y} in a hovertemplate is the
# y-axis's own hover label: the axis's hoverformat formats it, and plotly.js
# sets a negative number, or a negative exponent, there with U+2212, as on its
# tick labels. A format in the template (%{y:.3f}) goes straight to d3-format,
# which writes an ASCII hyphen. So a readout is a bare %{y}, and its precision
# is the axis's hoverformat. The break-even panels keep %{y:.1%}: their axis has
# no hoverformat, and a fraction is never negative.


# --------------------------------------------------------------------------- #
#  How the figures reach the page
# --------------------------------------------------------------------------- #
def _with_alt(fig: go.Figure, alt: str | None, compact: dict | None = None, *,
              dark: dict | None = None, roles: tuple[Role, ...] = ()) -> go.Figure:
    """``fig`` itself (not a copy), written to the page by ``blogkit.plotly_html``.

    That writes the figure's HTML itself rather than through Plotly's notebook
    renderer, so the page loads plotly.js once and no MathJax 2, and ``alt``
    (the cell's ``fig-alt``) becomes ``role="img"`` plus an ``aria-label``. Each
    figure's ``layout.width`` is its design width: it is drawn at that width or
    the text column's, whichever is narrower, at its fixed height.

    ``compact`` is the figure's compact override, the layout it takes while its
    plot is narrower than 576 px (a phone; see ``blogkit.plotly_html``). Each
    builder writes its own next to the desktop layout it changes.

    ``dark`` and ``roles`` are its dark mode (see ``blogkit.plotly_html``):
    ``roles`` for scaffolding colours only this figure uses, ``dark`` for any
    other dark-mode edit, in the same format as ``compact``.
    """
    return page_figure(fig, alt=alt, compact=compact, dark=dark, roles=roles)


# --------------------------------------------------------------------------- #
#  The compact layout (phones)
# --------------------------------------------------------------------------- #
# In the compact layout a plot is 300-575 px wide instead of 820-841, so labels
# that sat in the open at desktop width run off the right edge or into each
# other. Labels are placed for the narrowest case, a 360 px phone (a plot about
# 210 px wide between its axes), and checked at 390 and 820 px too.
#
# The right margin only has to clear half of the last x tick label ("500", "1"):
# the desktop's 40 px was room for labels that now sit inside the plot.
_COMPACT_MARGIN_R = 18


def _compact_curve_label(
    x, y, text: str, color: str, *, at: float, reach: float, side: str,
    xref: str = "x", yref: str = "y", log: bool = False, size: int = 12,
) -> dict:
    """A direct label for a curve, as an annotation for the compact layout.

    The label's near end sits at ``x = at`` (right-anchored if ``reach`` is to
    the left of ``at``, left-anchored if to the right), and its body runs
    toward ``reach``: the farthest the text can reach along the axis at the
    narrowest compact width. It sits ``side`` ("above" or "below") the curve's
    highest or lowest point over that stretch, a few pixels off, so the curve
    never runs through the text whatever the width.

    Placed this way round -- right-anchored above a rising curve or below a
    falling one, left-anchored the other way about -- the curve moves away
    from the label along its whole length. ``log``: the y-axis is logarithmic,
    where an annotation's y is given as log10 of the value.
    """
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    lo, hi = min(at, reach), max(at, reach)
    span = y[(x >= lo) & (x <= hi)]
    y_edge = float(span.max() if side == "above" else span.min())
    return dict(
        xref=xref, yref=yref, x=at, y=float(np.log10(y_edge)) if log else y_edge,
        text=text, showarrow=False, font=dict(size=size, color=color),
        xanchor="right" if reach < at else "left",
        yanchor="bottom" if side == "above" else "top",
        yshift=3 if side == "above" else -3,
    )


# --------------------------------------------------------------------------- #
#  Shared Monte-Carlo helpers
# --------------------------------------------------------------------------- #
def _add_spaghetti(
    fig: go.Figure,
    paths: pd.DataFrame,
    row: int,
    col: int,
    *,
    faint: Role = FAINT_PATH,
    max_paths: int = 300,
    seed: int = 0,
    identify: bool = False,
    hovertemplate: str | None = None,
) -> int:
    """Draw the raw simulation paths as a faint cloud, each path in ``faint``.

    Caps the number of drawn lines at ``max_paths`` (a uniform random subset,
    reproducible via ``seed``) so the figure stays light no matter how many
    paths were simulated. Returns the number of paths actually drawn.

    ``identify`` stamps each trace with ``meta.path``, the path's column label
    in ``paths``, and makes the trace hoverable. Two panels drawn from the same
    columns with the same ``seed`` draw the same subset in the same order, so
    the label is a key that pairs a path across panels -- which is what lets the
    linked-hover script in the post light up both at once. Off by default: it
    only earns its keep where that pairing means something.

    It also pins an explicit ``uid``. Plotly renders each trace into a ``<g>``
    classed ``trace<uid>``, so pinning it here is what lets that script find a
    path's SVG directly instead of assuming the DOM is in trace order.

    ``hovertemplate`` overrides the readout, and is ignored unless ``identify``.
    """
    cols = list(paths.columns)
    if len(cols) > max_paths:
        rng = np.random.default_rng(seed)
        cols = list(rng.choice(cols, size=max_paths, replace=False))
    line = dict(color=faint.light, width=0.6)
    for c in cols:
        hover = (
            dict(meta=dict(path=int(c)), uid=f"p{int(c)}r{row}",
                 hovertemplate=hovertemplate or "%{y:.3f}<extra></extra>")
            if identify else dict(hoverinfo="skip")
        )
        fig.add_trace(
            go.Scatter(x=paths.index, y=paths[c], mode="lines", line=line,
                       showlegend=False, **hover),
            row=row, col=col,
        )
    return len(cols)


def _add_percentile_band(
    fig: go.Figure,
    summary: pd.DataFrame,
    row: int,
    col: int,
    *,
    color: str = HERO,
    alpha: float = 0.13,
    lower: str = "CI Lower",
    upper: str = "CI Upper",
) -> None:
    """Shade the band between two summary columns (default the 95% interval).

    Implemented as an invisible upper boundary followed by a ``tonexty`` fill,
    so only the band shows -- no boundary lines, no hover clutter.
    """
    fig.add_trace(
        go.Scatter(x=summary.index, y=summary[upper], line=dict(width=0),
                   showlegend=False, hoverinfo="skip"),
        row=row, col=col,
    )
    fig.add_trace(
        go.Scatter(x=summary.index, y=summary[lower], fill="tonexty",
                   fillcolor=with_alpha(color, alpha), line=dict(width=0),
                   showlegend=False, hoverinfo="skip"),
        row=row, col=col,
    )


def _add_fraction_panel(
    fig: go.Figure,
    summary: pd.DataFrame,
    row: int,
    col: int,
    *,
    frac_col: str = "Fraction Above",
    hover_label: str = "Above break-even",
    color: str = HERO,
) -> None:
    """Lower panel: the fraction of paths above break-even, with a 50% guide.

    Only one series is drawn because "fraction below" is its complement; the
    50% dotted line is the reference a coin-flip story keeps returning to.
    """
    fig.add_trace(
        go.Scatter(x=summary.index, y=summary[frac_col], mode="lines",
                   line=dict(color=color, width=1.8),
                   hovertemplate=f"<b>{hover_label}:</b> %{{y:.1%}}<extra></extra>",
                   showlegend=False),
        row=row, col=col,
    )
    fig.add_hline(y=0.5, line_width=1.0, line_dash="dot",
                  line_color=GUIDE_LINE.light, row=row, col=col)
    fig.update_yaxes(range=[0, 1], tickformat=".0%",
                     title_text="", row=row, col=col)


def _apply_spikes(fig: go.Figure) -> None:
    """Vertical cursor spike that spans both panels (reads with x-unified hover)."""
    fig.update_xaxes(showspikes=True, spikemode="across", spikesnap="cursor",
                     spikedash="dot", spikethickness=1,
                     spikecolor=SPIKE_LINE.light)


# --------------------------------------------------------------------------- #
#  Wealth over time
# --------------------------------------------------------------------------- #
def create_wealth_plot(
    simulations: pd.DataFrame,
    summary: pd.DataFrame,
    title: str = "",
    *,
    max_paths: int = 300,
    seed: int = 0,
    alt: str | None = None,
) -> go.Figure:
    """Log-wealth fan chart over time, with the median/mean gap made visible.

    Two stacked panels sharing a period axis. Top: the individual wealth paths
    as a faint cloud (subsampled by ``_add_spaghetti``), the empirical 95%
    band, and the median (periwinkle) and mean (lime) on top; wealth is a
    multiple of starting wealth, so the dashed guide at 1.0 marks break-even
    and the y-axis is logarithmic. Bottom: the fraction of paths above
    break-even at each period.

    Both series are solid: dashes are reserved for reference lines (break-even,
    asymptotes), never for data, and each curve is labelled in place anyway.

    On the log axis the mean sits above the median because a few high paths pull
    the average up; that gap is the volatility drag. The colours make the point:
    periwinkle (median, band, fraction) is the honest, typical outcome; lime
    (mean) is its Jensen-overstating sibling, deliberately not the neutral or
    "look here" hue -- the reader should not mistake it for the baseline.

    Parameters
    ----------
    simulations
        Wide frame of wealth paths: one column per path, indexed by period,
        values being wealth as a multiple of the start (e.g. an ensemble's
        ``running_wealth_ratio``, where 1.0 is break-even).
    summary
        Per-period cross-path reduction on the same index -- e.g.
        ``EnsembleOfReturnsPaths.summarize_across_paths(..., threshold=1.0)``.
        Must carry ``Mean``, ``Median``, ``CI Lower``, ``CI Upper`` and
        ``Fraction Above``; the 1.0 threshold is what makes "Fraction Above"
        read as "above break-even". ``CI Lower``/``CI Upper`` are the empirical
        2.5/97.5 percentiles -- an asymmetric band, not a parametric interval.
    title
        Optional heading for the top subplot; omitted when empty. Each panel is
        labelled by its y-axis regardless, so a rendered figure carrying its own
        caption can leave this blank.
    max_paths, seed
        Forwarded to ``_add_spaghetti``: the cap on how many raw paths are
        drawn, and the RNG seed for the reproducible subsample above that cap.

    Returns
    -------
    go.Figure
        The assembled two-panel figure.
    """
    fig = make_subplots(
        rows=2, cols=1, shared_xaxes=True, row_heights=[2, 1],
        vertical_spacing=0.09,
        subplot_titles=(title, "") if title else None,
    )

    # ---- Top: raw paths, percentile band, then median & mean on top ----
    _add_spaghetti(fig, simulations, 1, 1, max_paths=max_paths, seed=seed)
    _add_percentile_band(fig, summary, 1, 1)

    fig.add_trace(
        go.Scatter(x=summary.index, y=summary["Median"], name="empirical median",
                   line=dict(color=HERO, width=2.5), showlegend=False,
                   hovertemplate="<b>empirical median:</b> %{y}<extra></extra>"),
        row=1, col=1,
    )
    fig.add_trace(
        go.Scatter(x=summary.index, y=summary["Mean"], name="empirical mean",
                   line=dict(color=SECONDARY, width=2), showlegend=False,
                   hovertemplate="<b>empirical mean:</b> %{y}<extra></extra>"),
        row=1, col=1,
    )
    # Float each label above its own line at 80% of the horizon. Plotly has no
    # automatic "avoid the curve" placement, so we lift the anchor by a fixed
    # fraction of the visible decade-range -- a roughly constant pixel gap, so
    # the line never cuts through the text whatever the y-range -- and let "top
    # right" run the text up and to the right. A text trace uses raw data
    # values, which sit correctly on the log axis.
    #
    # The mean gets more clearance than the median. Both are anchored at the same
    # lift above their own curve, but "top right" runs the text rightward, and the
    # mean is the steeper climb -- so by the end of the words its own line has
    # risen to meet them, while the flatter median stays put. The extra 0.03 of
    # the decade-range is worth about one letter-height at 13px on this panel.
    #
    # A curve can still climb more than its lift under the words, as the optimal
    # CRP's mean does over the last fifth of the horizon. Its label then ends at
    # 80% of the horizon instead of starting there ("top left"), over the stretch
    # before it, where a climbing curve is lower, and is lifted from the highest
    # point of that stretch. ``i_back`` is how far back the words reach at the
    # narrowest desktop plot (576 px) in Libre Baskerville, the wider of the
    # figure's two fonts.
    #
    # Compact layout: at phone width those labels would run off the right edge,
    # so they are hidden and drawn again as annotations that end at the
    # right-hand end of their curves. The mean is the upper curve in both
    # figures, so its label goes above it; the median's goes above it where it
    # rises (the optimal CRP, well below the mean) and below it where it falls
    # (the risky asset, where above would be into the curve).
    i_label = int(round(0.8 * (len(summary) - 1)))
    x_label = summary.index[i_label]
    span = np.log10(summary["CI Upper"].max()) - np.log10(summary["CI Lower"].min())
    i_back = int(round(0.55 * (len(summary) - 1)))
    i_reach = int(round(0.45 * (len(summary) - 1)))   # how far back a label reaches at 360 px
    label_traces, compact_labels = [], []
    for label, col_name, color, clearance in (
            ("empirical median", "Median", HERO, 0.08),
            ("empirical mean", "Mean", SECONDARY, 0.11)):
        lift = 10.0 ** (clearance * span)
        values = summary[col_name].to_numpy()
        climb = np.log10(values[i_label:].max() / values[i_label])   # decades, under the words
        if climb < clearance * span:
            base, textposition = values[i_label], "top right"
        else:
            base, textposition = values[i_back:i_label + 1].max(), "top left"
        label_traces.append(len(fig.data))
        fig.add_trace(
            go.Scatter(x=[x_label], y=[base * lift],
                       mode="text", text=[f"<b>{label}</b>"], textposition=textposition,
                       textfont=dict(size=13, color=color),
                       cliponaxis=False, hoverinfo="skip", showlegend=False),
            row=1, col=1,
        )
        rising = summary[col_name].iloc[-1] > summary[col_name].iloc[i_reach]
        compact_labels.append(_compact_curve_label(
            summary.index, summary[col_name], f"<b>{label}</b>", color,
            at=summary.index[-1], reach=summary.index[i_reach],
            side="above" if col_name == "Mean" or rising else "below", log=True, size=13))
    # Dashed guide at break-even (wealth = 1), no label: the line plus the 10^0
    # tick already say "break-even", so the text was redundant ink.
    fig.add_hline(y=1.0, line_width=1.2, line_dash="dash",
                  line_color=REFERENCE_LINE.light, row=1, col=1)

    # ---- Bottom: fraction of paths above break-even ----
    _add_fraction_panel(fig, summary, 2, 1)
    fig.update_yaxes(title_text="Fraction above break-even", row=2, col=1)

    # ---- Layout ----
    # exponentformat="power" + showexponent="all" force every tick into
    # scientific notation (10^n); the evenly-spaced powers of ten also make the
    # log scaling self-evident. Each panel is named by its y-axis title rather
    # than a subplot heading, so the figure reads under its own caption without
    # repeating it; automargin keeps the wider 10^n tick labels from being
    # clipped.
    fig.update_yaxes(type="log", title_text="Wealth",
                     exponentformat="power", showexponent="all", automargin=True,
                     hoverformat=".3e", row=1, col=1)
    fig.update_xaxes(title_text="Period", row=2, col=1)
    fig.update_layout(
        hovermode="x unified", hoverlabel=dict(namelength=-1),
        width=int(520 * GOLDEN_RATIO), height=560,
        # No figure-level title; the top margin just clears an optional subplot
        # heading. The series labels now sit inside the plot, so only a small
        # right margin is needed for the last x-tick.
        margin=dict(t=54, r=40),
        showlegend=False,
    )
    _apply_spikes(fig)
    # Compact layout: shorter, and the labels drawn as annotations (see above).
    # Without a subplot heading the top margin only has to clear the top tick
    # label. The bottom margin is 56 px, about 10 px more than the x-axis's tick
    # labels and title need (automargin's 45 px), and the figure 10 px taller, so
    # the panels keep their heights: the lower panel's rotated title, centred on
    # a panel shorter than it, reaches below the panel, and in Libre Baskerville
    # (about 30% wider than Apple's Baskerville) it would run 6 px past the
    # bottom of the figure.
    compact = {
        "layout": {"height": 490, "margin.b": 56, "margin.r": _COMPACT_MARGIN_R,
                   "annotations": compact_labels},
        "traces": {i: {"visible": False} for i in label_traces},
    }
    if not title:
        compact["layout"]["margin.t"] = 20
    return _with_alt(fig, alt, compact)


# --------------------------------------------------------------------------- #
#  Empirical growth rate: risky asset against optimal CRP
# --------------------------------------------------------------------------- #
def _band_ylim(
    summary: pd.DataFrame,
    from_period: int,
    *,
    pad: float = 0.08,
) -> list[float]:
    """A y-range framing the 95% band from ``from_period`` onward.

    The running growth rate is a running mean, so its spread falls like
    1/sqrt(n): the band at n = 1 is over twenty times the width of the band at
    n = 500. Left to autoscale, the axis fits the opening flips and squeezes
    the entire convergence -- the point of the panel -- into a few percent of
    the height. So the range is set from the band *after* the early blow-up and
    the opening periods are allowed to run off; the funnel narrowing into frame
    reads as the tail of a wider funnel, which is exactly what it is.
    """
    tail = summary.loc[summary.index >= from_period]
    lo, hi = float(tail["CI Lower"].min()), float(tail["CI Upper"].max())
    margin = pad * (hi - lo)
    return [lo - margin, hi + margin]


def _add_growth_convergence_panel(
    fig: go.Figure,
    simulations: pd.DataFrame,
    summary: pd.DataFrame,
    asymptote: float,
    row: int,
    col: int,
    *,
    max_paths: int,
    seed: int,
    hovertemplate: str,
) -> None:
    """One convergence panel: spaghetti, 95% band, asymptote, break-even.

    The asymptote is the figure's punchline, so it is drawn heavy -- it has to
    carry over a cloud of 300 paths and still read as the thing they are all
    converging to. Break-even is drawn first, and lighter: it is a reference the
    eye should find without competing with periwinkle where the two run close
    together (they nearly touch in the optimal-CRP panel, whose asymptote is
    only 0.013 nats).
    """
    _add_spaghetti(fig, simulations, row, col, max_paths=max_paths, seed=seed,
                   identify=True, hovertemplate=hovertemplate)
    _add_percentile_band(fig, summary, row, col)
    fig.add_hline(y=0.0, line_width=1.2, line_dash="dash",
                  line_color=REFERENCE_LINE.light, row=row, col=col)
    fig.add_hline(y=asymptote, line_width=3.0, line_dash="dash",
                  line_color=HERO, row=row, col=col)


def create_growth_rate_convergence_plot(
    simulations_risky: pd.DataFrame,
    summary_risky: pd.DataFrame,
    weights_risky: np.ndarray,
    simulations_optimal: pd.DataFrame,
    summary_optimal: pd.DataFrame,
    weights_optimal: np.ndarray,
    coin_flip_model: CoinFlipWithRisklessAssetModel,
    *,
    max_paths: int = 300,
    seed: int = 0,
    from_period: int | None = None,
    y_range_risky: tuple[float, float] | None = None,
    y_range_optimal: tuple[float, float] | None = None,
    alt: str | None = None,
) -> go.Figure:
    """The law of large numbers doing its work, on a lemon and on the demon.

    Two stacked panels sharing a period axis, each showing the same thing for a
    different portfolio: the per-path empirical growth rate ``W_n`` as a faint
    cloud, its empirical 95% band, and the theoretical asymptote ``W(w)`` the
    paths are converging to (periwinkle, dashed -- a reference line, hence the
    dash). Top is the risky asset alone; bottom is the growth-optimal CRP.

    The panels carry independent y-ranges, which is forced rather than chosen:
    the two asymptotes are -0.112 and +0.013 nats, so a range wide enough for
    the risky asset would put the optimal CRP's asymptote a couple of percent of
    the panel height off break-even, fusing it with the break-even line. The
    cost of independent ranges is that the reader cannot compare *levels* across
    panels by eye -- which is why break-even (neutral, dashed) is drawn in both.
    It is the shared landmark that survives the rescaling, and the whole story
    is where each periwinkle line falls relative to it: below in the top panel
    (the lemon, almost surely ruinous), above in the bottom (the demon, almost
    surely exponential). Without it the two panels would read as the same
    picture twice.

    There is no legend and no subplot headings. Both panels measure the same
    quantity in the same units, so the units are said once, in the figure title,
    and each y-axis is left to name only its portfolio; the asymptote is the one
    other mark, labelled in place with its value.

    Each path is tagged with ``meta.path`` and the figure with
    ``layout.meta.figure``, which together are the handles the post's linked-hover
    script needs (see :func:`_add_spaghetti`). The pairing they expose is real
    and is the reason the figure is drawn this way round: both panels are
    simulated from one tensor of coin flips, so path *i* in each is the same run
    of luck under a different allocation. Plotly cannot light up both at once on
    its own -- there is no cross-subplot linked highlighting -- so the figure
    only lays the handles out, and the script in the post does the work.

    Parameters
    ----------
    simulations_risky, simulations_optimal
        Wide frames of per-path running growth rates -- one column per path,
        indexed by period, in nats/period (an ensemble's
        ``running_growth_rate``, transposed).
    summary_risky, summary_optimal
        The matching per-period cross-path reductions, e.g.
        ``summarize_across_paths(ensemble.running_growth_rate, threshold=0.0)``.
        Only ``CI Lower``/``CI Upper`` are read -- the empirical 2.5/97.5
        percentiles, an asymmetric band rather than a parametric interval.
    weights_risky, weights_optimal
        The CRP weights ``[1 - f, f]`` each ensemble was simulated under; each
        panel's asymptote is ``coin_flip_model.growth_rate(weights)``.
    coin_flip_model
        Model supplying the theoretical growth rate for each asymptote.
    max_paths, seed
        Forwarded to ``_add_spaghetti`` (see :func:`create_wealth_plot`).
    from_period
        The period from which each y-range is fitted (see :func:`_band_ylim`);
        defaults to 5% of the horizon, which clears the early blow-up on both
        panels. Ignored for a panel given an explicit range.
    y_range_risky, y_range_optimal
        Explicit ``(low, high)`` overrides, in nats/period.

    Returns
    -------
    go.Figure
        The assembled two-panel figure.
    """
    # Everything arrives in nats and is drawn in nats, as the post quotes it.
    asymptote_risky = float(coin_flip_model.growth_rate(weights_risky))
    asymptote_optimal = float(coin_flip_model.growth_rate(weights_optimal))

    if from_period is None:
        from_period = max(10, int(round(0.05 * len(summary_risky))))

    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.08)

    # The readouts carry only what the reader cannot already see. Which panel is
    # which, the y-axis answers; what the units are, the title answers; and the
    # two boxes always surface together at the same period, so the period is said
    # once, in the upper one. What is left is a bare number. That also keeps the
    # box narrow, which is not incidental -- it sits directly on the cloud it is
    # reporting, so every word in it hides a path.
    #
    # The number is a bare %{y}, which the y-axis's hoverformat (".3f", set
    # below) formats with a true minus sign: see "Numbers in on-figure text".
    _add_growth_convergence_panel(
        fig, simulations_risky, summary_risky, asymptote_risky, 1, 1,
        max_paths=max_paths, seed=seed,
        hovertemplate="Period: %{x}<br>%{y}<extra></extra>",
    )
    _add_growth_convergence_panel(
        fig, simulations_optimal, summary_optimal, asymptote_optimal, 2, 1,
        max_paths=max_paths, seed=seed,
        hovertemplate="%{y}<extra></extra>",
    )

    # Each asymptote is labelled on the side away from break-even, so the tag
    # never lands in the gap between the two lines -- a gap only 0.013 nats wide
    # in the lower panel. The label rides over the spaghetti at the right-hand
    # end, so it needs a scrim to stay legible against the cloud.
    #
    # Compact layout: the same labels, shortened to fit a phone-width panel.
    # The units are in the figure title, and the caption calls the line the
    # asymptote.
    #
    # The value is quoted to four places, as the prose quotes W(1) and W(f*),
    # with a true minus sign.
    compact_layout = {}
    for row, asymptote in ((1, asymptote_risky), (2, asymptote_optimal)):
        value = fmt_signed(asymptote, 4)
        compact_layout[f"annotations[{len(fig.layout.annotations)}].text"] = f"asymptote = {value}"
        fig.add_annotation(
            xref=f"x{row if row > 1 else ''} domain", x=0.99,
            yref=f"y{row if row > 1 else ''}", y=asymptote,
            text=f"asymptotic growth = {value} nats / period",
            xanchor="right", yanchor="top" if asymptote < 0 else "bottom",
            yshift=-4 if asymptote < 0 else 4,
            showarrow=False, font=dict(size=12, color=HERO),
            bgcolor=_LABEL_SCRIM, borderpad=2,
        )

    # Both panels are the same quantity in the same units, so the units are
    # hoisted into the figure title and each y-axis is left to name only its
    # portfolio. That is what buys the larger type: the labels are now two words
    # rather than a sentence, so they can be read at a glance without running the
    # height of the panel and colliding across the boundary.
    for row, panel, y_range in ((1, "Risky Asset", y_range_risky),
                                (2, "Optimal Portfolio", y_range_optimal)):
        summary = summary_risky if row == 1 else summary_optimal
        fig.update_yaxes(
            title=dict(text=panel, font=dict(size=16), standoff=10),
            range=list(y_range) if y_range else _band_ylim(summary, from_period),
            automargin=True, hoverformat=".3f", row=row, col=1,
        )
    fig.update_xaxes(title_text="Period", row=2, col=1)
    fig.update_layout(
        title=dict(text="Growth rate (nats / period)", x=0.5, xanchor="center",
                   font=dict(size=18, color=TEXT.light)),
        # "closest", not "x unified": every path is its own trace, so a unified
        # hover would try to list all 300 of them at once. The linked-hover
        # script keys off layout.meta to find this figure among the page's other
        # Plotly divs without depending on a generated element id.
        hovermode="closest", hoverlabel=dict(namelength=-1),
        # The script reads its highlight style from here rather than repeating
        # the palette in JavaScript, where it would quietly drift out of step
        # with the brand module. It restores the faint style by remembering each
        # trace's own, so only the lit style has to be passed across.
        meta=dict(figure="growth-convergence", hero=HERO, litWidth=2.0),
        width=int(520 * GOLDEN_RATIO), height=700,
        margin=dict(t=70, r=40),
        showlegend=False,
    )
    # No _apply_spikes here, unlike the other figures. Plotly's spikedistance
    # defaults to no cutoff while hoverdistance stops at 20px, so on a cloud this
    # sparse the spike spends most of its time drawn to a path the cursor is
    # nowhere near -- appearing precisely when there is no readout to anchor it.
    # It also does not survive the script's Fx.hover echo, so it goes missing in
    # the one case it could have helped. Wrong in both directions; dropped.
    #
    # Compact layout: shorter, with the asymptote labels shortened (see above).
    compact_layout.update({"height": 600, "margin.t": 54, "margin.r": _COMPACT_MARGIN_R})
    # Dark mode: the readout's text. Plotly gives a "closest" readout the
    # hovered trace's colour over the paper as its box, and #444 or white text,
    # whichever contrasts more: #444 on the faint path's near-white box in light
    # mode (8.94), but white on its near-#222 box in dark mode. #c9c9c9 keeps
    # light mode's contrast to within 2% (8.79 on the faint path's #292929 box).
    dark = {"layout": {"hoverlabel.font.color": "#c9c9c9"}}
    return _with_alt(fig, alt, {"layout": compact_layout}, dark=dark)


# --------------------------------------------------------------------------- #
#  Probability of not losing money over time
# --------------------------------------------------------------------------- #
def create_no_loss_probability_plot(
    df: pd.DataFrame,
    title: str = "",
    *,
    alt: str | None = None,
) -> go.Figure:
    """P(no loss) over time: the exact tail probability and its Chernoff bound.

    A single log-y panel. The exact probability ``P(S_n >= 1)`` (periwinkle) is
    the true quantity; the Chernoff large-deviation bound ``e^{-n D_KL}`` (lime)
    is its upper bound, shown in contrast -- the same periwinkle/lime
    "true vs. bound" pairing as the mirage growth rate over the growth rate in
    fig-arithmetic_vs_geometric, drawn solid there and here alike. Both decay
    exponentially, so the y-axis is logarithmic; on it, exponential decay reads
    as a straight line.

    Parameters
    ----------
    df
        Indexed by period, with columns ``Exact`` and ``Chernoff bound`` (e.g.
        the output of ``generate_no_loss_probability_data``).
    title
        Optional panel title; omitted when empty.

    Returns
    -------
    go.Figure
        The assembled single-panel figure.
    """
    fig = make_subplots(rows=1, cols=1,
                        subplot_titles=(title,) if title else None)
    n = df.index

    fig.add_trace(
        go.Scatter(x=n, y=df["Chernoff bound"], name="Chernoff bound",
                   line=dict(color=SECONDARY, width=2), showlegend=False,
                   hovertemplate="<b>Chernoff bound:</b> %{y}<extra></extra>"),
    )
    fig.add_trace(
        go.Scatter(x=n, y=df["Exact"], name="exact probability",
                   line=dict(color=HERO, width=2.5), showlegend=False,
                   hovertemplate="<b>exact probability:</b> %{y}<extra></extra>"),
    )

    # Direct labels floated above each line at 80% of the horizon -- the same
    # lifted text-trace approach as create_wealth_plot, so the line never cuts
    # through the text on the log axis. Not bold: unlike the wealth chart, whose
    # labels sit over the spaghetti cloud, these sit on clean white, so the
    # weight would be gratuitous.
    #
    # Compact layout: from 80% of the horizon they would run off the right edge
    # of a phone-width plot, so they are hidden and drawn again as annotations.
    # Both curves fall, and at the same rate, so a label between them would run
    # into the upper one within its own width. So each goes on its curve's
    # outer side: the bound's runs rightward above it from half way, as its
    # curve drops away; the exact probability's ends at the right-hand end,
    # below its curve, which rises away to the left.
    i_label = int(round(0.8 * (len(df) - 1)))
    x_label = n[i_label]
    span = np.log10(df["Chernoff bound"].max()) - np.log10(df["Exact"].min())
    lift = 10.0 ** (0.08 * span)
    label_traces, compact_labels = [], []
    for label, col_name, color in (("exact probability", "Exact", HERO),
                                   ("Chernoff bound", "Chernoff bound", SECONDARY)):
        label_traces.append(len(fig.data))
        fig.add_trace(
            go.Scatter(x=[x_label], y=[df[col_name].iloc[i_label] * lift],
                       mode="text", text=[label], textposition="top right",
                       textfont=dict(size=13, color=color),
                       cliponaxis=False, hoverinfo="skip", showlegend=False),
        )
        if col_name == "Exact":
            where = dict(at=n[-1], reach=n[len(n) // 2], side="below")
        else:
            where = dict(at=n[len(n) // 2], reach=n[-1], side="above")
        compact_labels.append(_compact_curve_label(n, df[col_name], label, color,
                                                   log=True, size=13, **where))

    # dtick=1 pins one label per decade. Left to itself, Plotly adds intermediate
    # ticks at 2x10^n and 5x10^n on a short (~3-decade) log axis, and
    # exponentformat="power" then prints those as a bare "2" and "5" alongside
    # the 10^n decade labels -- unreadable without knowing the convention.
    fig.update_yaxes(type="log", title_text="Probability of not losing money",
                     exponentformat="power", showexponent="all", automargin=True,
                     dtick=1, hoverformat=".3e")
    fig.update_xaxes(title_text="Period")
    fig.update_layout(
        hovermode="x unified", hoverlabel=dict(namelength=-1),
        width=int(520 * GOLDEN_RATIO), height=460,
        margin=dict(t=54, r=40),
        showlegend=False,
    )
    _apply_spikes(fig)
    # Compact layout: shorter, and the labels drawn as annotations (see above).
    compact = {
        "layout": {"height": 400, "margin.r": _COMPACT_MARGIN_R, "annotations": compact_labels},
        "traces": {i: {"visible": False} for i in label_traces},
    }
    if not title:
        compact["layout"]["margin.t"] = 20
    return _with_alt(fig, alt, compact)


# --------------------------------------------------------------------------- #
#  The ladder of growth rates
# --------------------------------------------------------------------------- #
# The figure's symbols, set as the prose sets them: an italic letter (or phi)
# with an upright subscript, as \text{...} is in LaTeX. They are in the figure's
# own font, which is the body's serif (``blogkit.brand_plotly.FONT``; the page
# loads Libre Baskerville's italic for readers without Apple's Baskerville).
_F = "<i>f</i>"
_W_BH = "<i>W</i><sub>bh</sub>"
# phi is U+03C6, which Apple's Baskerville draws with a straight stroke, as the
# prose's \phi. U+03D5 (stroked in every font tested) is in neither Apple's
# Baskerville nor Georgia, nor Libre Baskerville, which has no Greek: it falls
# back to Times New Roman on a Mac, and to Lucida Grande, a sans-serif, behind
# Libre Baskerville and Georgia. So other readers get Georgia's (or Noto
# Serif's) looped U+03C6, TeX's \varphi.
_PHI_SELECT = "<i>φ</i><sub>select</sub>"
_PHI_DEMON = "<i>φ</i><sub>demon</sub>"
_PHI_MIRAGE = "<i>φ</i><sub>mirage</sub>"
_GAP_LABEL_HEIGHT = 16          # px: a phi label's box at 12 px, subscript included
_PHI_SIZE = 14.4                # px: the phi labels in both layouts, 20% over the
                                # curve labels' 12 (the subscript keeps its 70%)
_STAR_SIZE = 13                 # px: f*'s star, tip to tip
# A phi label's xshift from its arrow, on the arrow's left and on its right
# (phi_mirage, on a phone): the box sits about 1-2 px outside the ink (plotly's
# padding and the glyphs' side bearings), so the ink is 4-5 px from the
# arrow's line, measured across, in Apple's Baskerville and in Libre
# Baskerville (whose phi is Georgia's) alike. Whole px: plotly.js rounds an
# annotation's position to them.
_PHI_XSHIFT_LEFT, _PHI_XSHIFT_RIGHT = -3, 2
# The x-axis title, desktop and compact (on a phone the long one runs past the
# figure's right edge).
_X_TITLE = f"{_F}, the fraction of wealth in the risky asset"
_X_TITLE_COMPACT = f"{_F}, the fraction in the risky asset"

# This figure's own scaffolding, light and dark (contrast against the page, #fff
# then #222). phi_demon's two regions: a periwinkle tint where the demon gains
# (W above the buy-and-hold rate) and a hatched grey where it loses, told apart
# by pattern as well as by hue. Both are opaque, so the break-even line is
# drawn above them.
_GAIN_FILL = Role("#e9e9fe", "#2e2e40")      # 1.20 -> 1.20 (periwinkle at 16%; W on it: 3.11 / 3.57)
_LOSS_FILL = Role("#f0f0f0", "#2c2c2c")      # 1.14 -> 1.14
_LOSS_HATCH = Role("#b8b8b8", "#505050")     # 1.98 -> 1.97


def _sign_change(f: np.ndarray, y: np.ndarray) -> float:
    """The one interior f where ``y`` changes sign, by linear interpolation
    between the grid points either side of it."""
    i = int(np.where(y[:-1] * y[1:] < 0.0)[0][0])
    return float(f[i] - y[i] * (f[i + 1] - f[i]) / (y[i + 1] - y[i]))


def _region(f: np.ndarray, lower: np.ndarray, upper: np.ndarray, fill: dict) -> go.Scatter:
    """The region between two curves over ``f``, as one closed shape.

    Not fill="tonexty": the hover box is drawn as a legend, and any tonexty
    trace turns its order to "reversed", which no layout setting undoes while
    the figure has no legend of its own.
    """
    return go.Scatter(x=np.concatenate([f, f[::-1]]), y=np.concatenate([lower, upper[::-1]]),
                      fill="toself", line=dict(width=0), mode="lines",
                      showlegend=False, hoverinfo="skip", **fill)


def create_arithmetic_vs_geometric_plot(
    df: pd.DataFrame,
    opt_result_for_CRP: opt.OptimizeResult,
    *,
    alt: str | None = None,
) -> go.Figure:
    """The ladder of growth rates under W(f), across the allocation f.

    One panel against f, in nats per period, with the four rungs of the
    post's ledger, from the bottom up: the chord (1 - f) W(0) + f W(1) (a thin
    ink line), the buy-and-hold rate W_bh (a dashed ink line), the growth rate
    W(f) = E[ln Y(f)] (periwinkle) and the mirage growth rate ln E[Y(f)]
    (lime). Three arrows at one f measure the gaps between them, each from the
    rung subtracted up to the one it is subtracted from: phi_select,
    phi_demon and phi_mirage. phi_demon is shaded across f: a periwinkle tint
    where it is positive (the demon's gain) and hatched grey where it is
    negative. The growth-optimal f* is a star, with no label (the caption says
    what it marks); W's zero crossings are where it meets the solid break-even
    line, unmarked; and no number is printed on the figure (the hover readout
    has them).

    Every curve is labelled directly, in ink (the curve carries the colour,
    its label does not), so there is no legend; the figure draws no title,
    since a rendered figure carries its caption instead. ``df`` is
    ``plotting_data.generate_arithmetic_vs_geometric_data``'s frame.
    """
    f = df.index.to_numpy()
    f_star = float(opt_result_for_CRP.x)
    growth_star = -float(opt_result_for_CRP.fun)      # W(f*), nats per period
    mirage = df["Mirage Growth Rate"].to_numpy()      # ln E[Y(f)]
    growth = df["Growth Rate"].to_numpy()             # W(f) = E[ln Y(f)]
    bh = df["Buy-and-Hold"].to_numpy()                # W_bh, the same at every f
    chord = df["Chord"].to_numpy()                    # (1 - f) W(0) + f W(1)
    f_even = _sign_change(f, df["phi_demon"].to_numpy())   # W = W_bh again (2 f* for a fair coin)

    def at(x: float) -> int:
        """Index of the grid point nearest ``x``."""
        return int(np.argmin(np.abs(f - x)))

    # The y-axis is drawn at a fixed scale in each layout (the figure's height
    # is fixed, and so is its range), so a clearance in pixels is a fixed
    # distance in nats: px per nat, desktop and compact.
    y_range = (-0.125, 0.205)
    # Compact: the same height as before, with less margin above and below the
    # plot (the x-axis title still fits), for a taller plot.
    height, margin_t, margin_b = 480, 20, 80
    height_compact, margin_t_compact, margin_b_compact = 440, 14, 66
    y_scale = (height - margin_t - margin_b) / (y_range[1] - y_range[0])
    y_scale_compact = (height_compact - margin_t_compact - margin_b_compact) / (y_range[1] - y_range[0])

    # Compact layout (a phone): the attributes it changes, filled in as each
    # mark is placed, next to the desktop value it replaces. Labels are placed
    # for the narrowest plot: at 360 px, 209 px between the axes, or 203 px in
    # Libre Baskerville, whose wider tick labels push the plot's left edge.
    compact = {}
    fig = go.Figure()

    # ---- phi_demon, shaded: the regions first (beneath), crisp lines on top ---
    # Split where W crosses W_bh, so each region is one closed shape: the tint
    # from W_bh up to W where the demon gains, the hatching from W up to W_bh
    # where it loses.
    gain, loss = f < f_even, f > f_even
    fig.add_trace(_region(np.append(f[gain], f_even), np.append(bh[gain], bh[0]),
                          np.append(growth[gain], bh[0]),
                          dict(fillcolor=_GAIN_FILL.light)))
    fig.add_trace(_region(np.insert(f[loss], 0, f_even), np.insert(growth[loss], 0, bh[0]),
                          np.insert(bh[loss], 0, bh[0]),
                          dict(fillpattern=dict(shape="/", size=7, solidity=0.15,
                                                bgcolor=_LOSS_FILL.light, fgcolor=_LOSS_HATCH.light))))

    # ---- The four rungs --------------------------------------------------------
    # The hover box lists them in trace order, which is the order they lie in
    # at f*, top to bottom. ``zorder`` draws W over the others where they meet.
    for y, name, line, z in (
        (mirage, "mirage growth rate", dict(color=SECONDARY, width=2), 1),
        (growth, "growth rate", dict(color=HERO, width=3), 2),
        (bh, _W_BH, dict(color=STRONG.light, width=1.2, dash="dash"), 1),
        (chord, "chord", dict(color=STRONG.light, width=1.2), 1),
    ):
        fig.add_trace(go.Scatter(x=f, y=y, line=line, name=name, showlegend=False, zorder=z,
                                 hovertemplate=f"<b>{name}:</b> %{{y}}<extra></extra>"))
    fig.add_trace(
        go.Scatter(x=[f_star], y=[growth_star], mode="markers",
                   marker=dict(color=ACCENT, size=_STAR_SIZE, symbol="star"),
                   hoverinfo="skip", showlegend=False, zorder=5))

    label_font = dict(size=12, color=TEXT.light)

    # ---- Curve labels ---------------------------------------------------------
    # Placed by _compact_curve_label in both layouts (but for W's on the
    # desktop, pinned to the curve): each label ends at ``at``,
    # its body runs toward ``reach`` (as far as the text reaches at the
    # layout's narrowest width: a 576 px plot for the desktop layout, 309 px
    # for the compact one), and it sits just clear of the curve's highest or
    # lowest point over that stretch, on the side the curve moves away from.
    i = len(fig.layout.annotations)
    # The mirage growth rate rises: right-anchored above it.
    fig.add_annotation(**_compact_curve_label(
        f, mirage, "mirage growth rate", TEXT.light, at=0.66, reach=0.44, side="above"))
    compact[f"annotations[{i}]"] = _compact_curve_label(
        f, mirage, "mirage growth rate", TEXT.light, at=0.66, reach=0.14, side="above")
    # W: away from the star (where the label would read as the star's), under
    # its right flank as it falls past W_bh: the box's top right corner is
    # pinned to the curve at f = 0.83 (1 px above it), so the words hang below
    # and left of the curve, about 5 px off it, in the open space between the
    # dashed W_bh line and the chord (20 px or more from each).
    k = at(0.83)
    fig.add_annotation(x=f[k], y=growth[k], text="growth rate", xanchor="right",
                       yanchor="top", yshift=1, showarrow=False, font=label_font)
    # Compact: there is no room for the words there on a phone (in Libre
    # Baskerville they would cross the phi_select arrow or the chord), nor by
    # the hump, between the mirage growth rate and the ladder. So they start
    # just right of the ladder, at f = 0.56, and sit 3 px above W where it
    # starts down towards the break-even line (0.589), the curve visibly
    # falling away under the words; below the phi_mirage label, and clear of
    # the arrows and the star.
    compact[f"annotations[{i + 1}]"] = _compact_curve_label(
        f, np.maximum(growth, 0.0), "growth rate", TEXT.light, at=0.56, reach=0.92, side="above")
    # The chord falls: right-anchored below it.
    fig.add_annotation(**_compact_curve_label(
        f, chord, "chord", TEXT.light, at=0.30, reach=0.25, side="below"))
    compact[f"annotations[{i + 2}]"] = _compact_curve_label(
        f, chord, "chord", TEXT.light, at=0.30, reach=0.14, side="below")
    # W_bh: just above its line at f = 0.9, where the space above it is empty
    # (beyond f = 2 f* = 0.760, W is below W_bh, and so is the hatching).
    fig.add_annotation(x=0.9, y=bh[0], text=_W_BH, xanchor="center", yanchor="bottom",
                       yshift=3, showarrow=False, font=label_font)

    # ---- The ladder: three arrows at one f, from each rung to the next ----------
    # Each arrow runs from the rung subtracted (its tail) up to the one it is
    # subtracted from (its head), so each reads "head minus tail". Its label is
    # to its left, level with the arrow's middle, unless that would bring it
    # within 3 px of a line over the stretch the label covers (``reach``, at the
    # layout's narrowest width): then it moves just far enough along the arrow.
    # Both layouts at f = 0.5, where W (0.0085 nats) is still two-thirds of its
    # maximum: the phi_demon arrowhead ends visibly on the curve, clear of the
    # break-even line. (From f = 0.53 on, W is 0.006 nats or less above zero,
    # and the head can be read as pointing at the line.) ``reach``: how far from
    # the arrow its label can reach (the widest label, at the layout's
    # narrowest plot, in Libre Baskerville).
    #
    # Compact: phi_mirage's label is to the right of its arrow. To the left, on
    # a phone, it would sit over W's hump and the star, under the mirage growth
    # rate, with no room for Libre Baskerville's wider text; to the right is
    # open space, between W falling away and the mirage growth rate climbing.
    i = len(fig.layout.annotations)
    phi_font = dict(label_font, size=_PHI_SIZE)
    grow = _PHI_SIZE / label_font["size"]               # reach and box were measured at 12 px
    for f_ladder, reach, scale, layout in ((0.5, 0.10 * grow, y_scale, None),
                                           (0.5, 0.23 * grow, y_scale_compact, compact)):
        j = at(f_ladder)
        clear = (_GAP_LABEL_HEIGHT * grow / 2 + 3) / scale   # half the label and 3 px, in nats
        for n, (tail, head, text, below, above, right) in enumerate((
            (chord, bh, _PHI_SELECT, chord, bh, False),
            (bh, growth, _PHI_DEMON, bh, np.minimum(growth, 0.0), False),
            (growth, mirage, _PHI_MIRAGE, np.maximum(growth, 0.0), mirage, layout is not None),
        )):
            span = (f >= f[j]) & (f <= f[j] + reach) if right else (f >= f[j] - reach) & (f <= f[j])
            lo, hi = below[span].max() + clear, above[span].min() - clear
            y = float(np.clip(0.5 * (tail[j] + head[j]), lo, hi)) if lo <= hi else 0.5 * (lo + hi)
            arrow = dict(x=f[j], y=head[j], ax=f[j], ay=tail[j], xref="x", yref="y",
                         axref="x", ayref="y", text="", showarrow=True, arrowhead=2,
                         arrowsize=1, arrowwidth=1.2, arrowcolor=TEXT.light,
                         standoff=0, startstandoff=0, borderpad=0, borderwidth=0)
            label = dict(x=f[j], y=y, text=text, xanchor="left" if right else "right",
                         yanchor="middle", xshift=_PHI_XSHIFT_RIGHT if right else _PHI_XSHIFT_LEFT,
                         showarrow=False, font=phi_font)
            if layout is None:
                fig.add_annotation(**arrow)
                fig.add_annotation(**label)
            else:
                layout[f"annotations[{i + 2 * n}]"] = arrow
                layout[f"annotations[{i + 2 * n + 1}]"] = label

    # Fixed ranges: autorange would also widen them to fit the labels, by a
    # different amount at each width.
    fig.update_yaxes(title_text="nats per period", hoverformat=".4f",
                     range=list(y_range), autorange=False,
                     # break-even: a thin solid line, over the shading
                     zeroline=True, zerolinecolor=REFERENCE_LINE.light, zerolinewidth=1,
                     zerolinelayer="above traces")
    # The hover box's title, "f = 0.380": a unified hover title does not take the
    # axis's hoverformat, so it is written into the template (f is never
    # negative, so d3-format's hyphen-minus never shows).
    x_hoverformat = ".3f"
    fig.update_xaxes(title_text=_X_TITLE, hoverformat=x_hoverformat, range=[-0.02, 1.02],
                     autorange=False, unifiedhovertitle=dict(text=f"{_F} = %{{x:{x_hoverformat}}}"))
    compact["xaxis.title.text"] = _X_TITLE_COMPACT
    fig.update_layout(
        hovermode="x unified", hoverlabel=dict(namelength=-1),
        width=820, height=height, margin=dict(t=margin_t, b=margin_b, r=24),
        showlegend=False,
    )
    # Compact layout: a little shorter, and narrower margins (the tick labels
    # and axis titles still fit), for a bigger plot. The x-axis title is centred
    # on the plot, which the y-axis's tick labels and title push right of the
    # figure's centre; in Libre Baskerville it would run 9 px past the right
    # edge of a 360 px phone. So the y-axis title sits 8 px from its tick
    # labels (plotly.js's default leaves about 16), and the right margin is
    # 15 px wider: the plot moves 11 px left, and is 8 px narrower.
    compact.update({"height": height_compact, "margin.t": margin_t_compact, "margin.b": margin_b_compact,
                    "margin.l": 60, "margin.r": _COMPACT_MARGIN_R + 15, "yaxis.title.standoff": 8})
    return _with_alt(fig, alt, {"layout": compact}, roles=(_GAIN_FILL, _LOSS_FILL, _LOSS_HATCH))
