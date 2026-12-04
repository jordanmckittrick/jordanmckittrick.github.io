#!/usr/bin/env python3
"""Layout checks for the built site: does each page fit the screen it is read on?

Usage::

    uv run python tools/check_layout.py                          # every non-draft post
    uv run python tools/check_layout.py --pages shannons-demon stranded
    uv run python tools/check_layout.py --out _layout/after --diff-against _layout/before
    uv run python tools/check_layout.py --sweep-only --pages stranded   # every 10 px, 320-1440
    uv run python tools/check_layout.py --sweep-only --modes dark       # the sweep in one mode

It serves ``_site/`` (build it first: ``uv run quarto render``) on a local port
and loads each page in headless Chromium (Playwright) at viewport widths of
1440, 1180, 820, 390 and 360 px, in light mode and in dark mode. Dark mode is
switched on the way a reader does it: by clicking the navbar toggle (opening
the collapsed navbar first on narrow screens). Each load is a fresh browser
context, so nothing carries over between widths or modes, with the system
colour scheme set to light: a first visit follows the system setting
(``respect-user-color-scheme`` in ``_quarto.yml``), so this pins light mode.

What it measures, per page, width and mode:

* the page's ``scrollWidth`` against the viewport width;
* the left and right edges of the text column (``main``'s content box);
* for every figure (each ``div#fig-*``, plus any unlabelled code-cell output
  holding a plot or image): the left and right edges of its plot (the Plotly
  div, or else its image), of its caption, and of its overlay labels (the HTML
  labels a figure draws over or around its plot, such as the simplex's point,
  line, vertex and contour labels, its readout and its slider labels: see
  ``OVERLAY_LABELS``; hidden ones are skipped), and whether any of them lies
  outside the column;
* the number of ``mjx-container`` elements (MathJax 3) and ``.MathJax_SVG``
  elements (MathJax 2), the ``<script>`` tags that load MathJax 2, and those
  that load plotly.js (by URL, or inlined as a bundle);
* console errors and uncaught page errors;
* whether MathJax started: before measuring, each load waits for fonts, MathJax
  and every Plotly figure to finish, but waits for MathJax (up to 10 s) only
  on a page with a ``<script src>`` that loads it; a page without one, such as
  the landing page, is not held up;
* when the page is wider than the viewport, the outermost elements that make it
  so (anything inside a scrolling or clipping box is skipped, since it cannot
  widen the page).

What it writes, under ``--out`` (default ``_layout/latest/``; ``_layout/`` is
git-ignored):

* ``figures/<post>_<figure>_<width>_<mode>.png``: each figure with its caption,
  framed by the text column so overflow past either edge shows;
* ``plots/<post>_<figure>_<width>_<mode>.png``: the plot (or image) alone,
  for pixel diffs: pinned to the top of the viewport at its measured size, so
  that its pixels do not depend on where it sits on the page (see ``PIN_JS``);
  one too big for the viewport is cropped in place instead;
* ``<post>_contact.png``: one contact sheet per post (rows are figures, columns
  are widths, light and dark side by side);
* ``measurements.json`` (everything above) and ``summary.md`` (the same as
  tables).

The width sweep (``--sweep``, or ``--sweep-only``) loads each page afresh at
every viewport width from 320 to 1440 px in steps of 10 (``SWEEP_WIDTHS``), in
each mode of ``--modes`` (both, by default), and measures only: no
screenshots. It applies the same width checks as above (page width; plot,
caption and overlay labels inside the column), so a band of widths between the
five fixed ones can't hide a failure, and reports the failing widths as bands.
Dark mode is loaded as a returning reader's saved choice loads it, with
Quarto's ``quarto-color-scheme`` key set in localStorage before the page loads,
so the sweep also covers each figure's first draw in dark mode (the five fixed
widths cover the toggle). It takes several minutes per mode, so it is not part
of the default run.

The resize check loads each page at the widest width, resizes the viewport
down through the other widths and back up, and compares every figure's plot
(and, for a Plotly figure, the SVG drawn in it) and caption edges and height at
each step with a fresh load at that width; back at the widest width it also
pixel-diffs each plot against the fresh load's crop. Skip it with
``--no-resize-check``.

``--diff-against DIR`` compares every ``plots/`` crop with the one of the same
name in an earlier run and reports the number of differing pixels; nonzero
diffs are written to ``plots-diff/``. The diff is a report, not a failure.

The contrast report (in ``summary.md``, raw data in ``contrast.json``) lists,
for each figure, every colour it draws in dark mode next to the same element's
colour in light mode at the same width, each with its WCAG 2 contrast against
what it is drawn on: the page, the figure's paper or plot area, or a box of
its own (an annotation's, a hover label's, a label's background). Colours are
composited at their effective alpha and rounded to 8 bits, as the browser
paints them. It covers a Plotly figure's SVG (gridlines, ticks, titles, traces,
shapes, annotations, and the hover box, read after a hover is triggered on
it), its paper and mode bar; the simplex's overlay labels, readout, slider
track and ticks; and any figure caption not in the body text colour (which
includes the landing page's hand-built ``<figure>``). Each colour is data (one
of the brand's three data colours, at any alpha), scaffolding, or page text (a
caption). It flags scaffolding more than 10% off its light-mode contrast, text
below 4.5:1 in dark mode that is not below it in light mode, and a label halo
that is not the colour of the background behind it. Faint lines are also
listed with the contrast of 1, 5, 20 and 50 overlapping copies. A flag on a
published page (its source is not ``draft: true``) fails the run; on a draft
it is reported only.

It exits 1 if, on any page at any width or mode:

* the page is wider than the viewport;
* a figure's plot, caption or overlay labels lie outside the text column
  (0.5 px tolerance), at any of the five widths or, with ``--sweep``, any width
  of the sweep;
* MathJax 2 is on the page (a script tag, or ``.MathJax_SVG`` output);
* the page loads MathJax and it has not started after 10 s (its script failed
  to load, say), at any of the five widths, in the sweep or the resize check;
* plotly.js is loaded more than once;
* the resize check finds a figure that does not return to its fresh layout;
* the contrast report flags a colour on a published page.

Console errors are reported but do not fail the run. Needs network access:
pages load MathJax and plotly.js from their CDNs. Setup, once::

    uv sync && uv run playwright install chromium
"""

from __future__ import annotations

import argparse
import functools
import http.server
import json
import sys
import threading
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_post  # noqa: E402  (front-matter reader, for draft status)

WIDTHS = (1440, 1180, 820, 390, 360)
SWEEP_WIDTHS = tuple(range(320, 1441, 10))
MODES = ("light", "dark")
VIEWPORT_HEIGHT = 900
TOLERANCE_PX = 0.5
# HTML labels a figure draws over or around its plot: Stranded's simplex draws
# every label, its readout and its slider labels as HTML positioned over the
# plot, and these can reach past the plot (and the column) where Plotly's own
# text would be clipped. Each must lie inside the text column.
OVERLAY_LABELS = (".simplex-olabel, .simplex-readout, .simplex-landmark, "
                  ".simplex-q-label, .simplex-thumb-label")


# --------------------------------------------------------------------------- #
#  Pages
# --------------------------------------------------------------------------- #
def is_draft(qmd: Path) -> bool:
    d = check_post.load_doc(qmd.resolve()).front_value("draft")
    return d is not None and check_post.yaml_scalar(d[1]).lower() == "true"


def default_pages(root: Path) -> list[str]:
    """Slugs of every post whose ``draft:`` is not true."""
    return [q.parent.name for q in sorted((root / "posts").glob("*/index.qmd"))
            if not is_draft(q)]


def is_published(path: str, root: Path = REPO_ROOT) -> bool:
    """Whether the page at the site-relative ``path`` is published: its source
    (``posts/x/index.html`` from ``posts/x/index.qmd``, ``about.html`` from
    ``about.qmd``) is not ``draft: true``. A page with no .qmd source counts as
    published."""
    qmd = root / Path(path).with_suffix(".qmd")
    return not qmd.is_file() or not is_draft(qmd)


def page_path(spec: str) -> tuple[str, str]:
    """(name, site-relative URL path) for a slug, a post folder/qmd, or an .html path."""
    s = spec.strip().rstrip("/")
    if s.endswith(".html"):
        name = Path(s).parent.name if Path(s).name == "index.html" else Path(s).stem
        return name or "index", s.lstrip("/")
    if s.endswith(".qmd"):
        s = str(Path(s).parent)
    slug = Path(s).name
    return slug, f"posts/{slug}/index.html"


# --------------------------------------------------------------------------- #
#  A static file server for _site/
# --------------------------------------------------------------------------- #
class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):  # noqa: D401 - silence per-request logging
        pass


class SiteServer:
    def __init__(self, directory: Path):
        handler = functools.partial(_QuietHandler, directory=str(directory))
        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}/"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.httpd.shutdown()
        self.httpd.server_close()


# --------------------------------------------------------------------------- #
#  In-page JavaScript
# --------------------------------------------------------------------------- #
# Resolves once fonts, MathJax (2 or 3) and every Plotly div have finished.
# Waits for MathJax only on a page with a <script src> that loads it, for up
# to 10 s; returns {mathjax: "none" | "started" | "did not start"}. "did not
# start" (the script failed to load, say) is a failure: see settle_failures.
SETTLE_JS = """
async () => {
  const sleep = (ms) => new Promise(r => setTimeout(r, ms));
  const frame = () => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
  await document.fonts.ready;
  const loadsMathJax = [...document.querySelectorAll('script[src]')].some(s => /mathjax/i.test(s.src));
  let mathjax = 'none';
  if (loadsMathJax) {
    for (let i = 0; i < 100; i++) {         // MathJax 3 may not exist yet (defer)
      const MJ = window.MathJax;
      if (MJ && ((MJ.startup && MJ.startup.promise) || MJ.Hub)) break;
      await sleep(100);
    }
    const MJ = window.MathJax;
    mathjax = 'did not start';
    try {
      if (MJ && MJ.startup && MJ.startup.promise) { await MJ.startup.promise; mathjax = 'started'; }
      else if (MJ && MJ.Hub && MJ.Hub.Queue) { await new Promise(r => MJ.Hub.Queue(r)); mathjax = 'started'; }
    } catch (e) {}
  }
  for (let i = 0; i < 200; i++) {
    const gds = [...document.querySelectorAll('.plotly-graph-div')];
    if (gds.every(gd => gd._fullLayout && gd.querySelector('.main-svg'))) break;
    await sleep(100);
  }
  await document.fonts.ready;
  await frame();
  await sleep(400);
  await frame();
  return {mathjax};
}
"""


def settle_failures(settled: dict) -> list[str]:
    """A page that loads MathJax, where MathJax did not start (SETTLE_JS's result)."""
    if settled.get("mathjax") == "did not start":
        return ["MathJax did not start: the page loads it, but it was not running after 10 s"]
    return []

MEASURE_JS = """
([tol, overlaySel]) => {
  const de = document.documentElement;
  const vw = de.clientWidth;
  const box = (el) => {
    const b = el.getBoundingClientRect();
    return {left: b.left + scrollX, right: b.right + scrollX,
            top: b.top + scrollY, bottom: b.bottom + scrollY};
  };
  const union = (rs) => rs.length ? {
    left: Math.min(...rs.map(r => r.left)), right: Math.max(...rs.map(r => r.right)),
    top: Math.min(...rs.map(r => r.top)), bottom: Math.max(...rs.map(r => r.bottom))} : null;
  const nonEmpty = (el) => { const b = el.getBoundingClientRect(); return b.width > 0 && b.height > 0; };
  const out = {viewport: vw, innerWidth: innerWidth,
               scrollWidth: Math.max(de.scrollWidth, document.body.scrollWidth),
               dark: document.body.classList.contains('quarto-dark')};

  // Text column: main's content box.
  const main = document.querySelector('main#quarto-document-content') || document.querySelector('main');
  let col = null;
  if (main) {
    const s = getComputedStyle(main), b = box(main);
    col = {left: b.left + parseFloat(s.paddingLeft) + parseFloat(s.borderLeftWidth),
           right: b.right - parseFloat(s.paddingRight) - parseFloat(s.borderRightWidth)};
  }
  out.column = col;

  // Figures: every div#fig-*, plus unlabelled code-cell output with a plot/image.
  const containers = [...document.querySelectorAll('div[id^="fig-"]')];
  document.querySelectorAll('.cell-output-display').forEach(d => {
    if (!d.closest('div[id^="fig-"]') && d.querySelector('.plotly-graph-div, img')) containers.push(d);
  });
  const set = new Set(containers);
  const owner = (e) => { let a = e.parentElement; while (a && !set.has(a)) a = a.parentElement; return a; };
  const outside = (r) => !!(col && r && (r.left < col.left - tol || r.right > col.right + tol));
  let cellN = 0;
  out.figures = containers.map(c => {
    const owned = (sel) => [...c.querySelectorAll(sel)].filter(e => owner(e) === c && nonEmpty(e));
    let media = owned('.plotly-graph-div'), kind = 'plotly';
    if (!media.length) { media = owned('img'); kind = 'img'; }
    if (!media.length) { media = owned('svg'); kind = 'svg'; }
    const cap = owned('figure > figcaption').filter(f => f.parentElement.parentElement === c ||
                                                       owner(f.parentElement) === c)[0];
    const fid = c.id || ('cell-' + (cellN + 1));
    c.setAttribute('data-layout-fig', fid);
    media.forEach(m => m.setAttribute('data-layout-media', fid));
    const plot = union(media.map(box));
    // What plotly.js drew (its SVG), which need not fill the div it sits in.
    const drawn = kind === 'plotly' ? union(media.map(m => m.querySelector('.main-svg')).filter(Boolean).map(box)) : null;
    const caption = cap ? box(cap) : null;
    // Overlay labels: visible ones only (a hidden contour value can't be cut off).
    const shown = (e) => {
      if (!nonEmpty(e)) return false;
      for (let a = e; a && a !== c; a = a.parentElement) {
        const s = getComputedStyle(a);
        if (s.visibility === 'hidden' || s.display === 'none' || +s.opacity === 0) return false;
      }
      return true;
    };
    const labelEls = [...c.querySelectorAll(overlaySel)].filter(e => owner(e) === c && shown(e));
    const labelBoxes = labelEls.map(box);
    const labels = union(labelBoxes);
    const labels_outside = labelEls.map((e, k) => ({e, b: labelBoxes[k]})).filter(x => outside(x.b))
      .map(x => ({text: (x.e.textContent || '').replace(/\\s+/g, ' ').trim().slice(0, 40),
                  left: Math.round(x.b.left * 10) / 10, right: Math.round(x.b.right * 10) / 10}));
    // Extent of the figure's HTML (not SVG) content, for framing screenshots:
    // overlay labels can reach past the plot, while SVG paths can run far
    // outside a clipped plot area and would mislead.
    const html = [c, ...c.querySelectorAll('*')].filter(e => !(e instanceof SVGElement) && nonEmpty(e));
    const ink = union(html.map(box));
    if (!c.id) ++cellN;
    return {id: fid, kind, n_media: media.length,
            plot, drawn, caption, ink, labels, n_labels: labelEls.length, labels_outside,
            plot_outside: outside(plot), caption_outside: outside(caption)};
  });

  // MathJax and plotly.js.
  const scripts = [...document.scripts];
  out.mjx_container = document.querySelectorAll('mjx-container').length;
  out.mathjax_svg = document.querySelectorAll('.MathJax_SVG').length;
  out.mathjax2_scripts = scripts.map(s => s.src).filter(u => /mathjax\\/2\\.|\\/MathJax\\.js(\\?|$)/i.test(u));
  const plotlyRe = /(^|\\/)plotly(-[a-z]+)?(-[0-9.]+|-latest)?(\\.min)?\\.js(\\?|$)/i;
  out.plotly_scripts = scripts.map(s => s.src).filter(u => u && plotlyRe.test(new URL(u).pathname))
    .concat(scripts.filter(s => !s.src && /plotly\\.js v\\d/.test(s.text.slice(0, 400))).map(() => '(inline bundle)'));

  // What makes the page wider than the viewport: the outermost overflowing
  // elements that no scrolling/clipping ancestor contains.
  out.overflowing = [];
  if (out.scrollWidth > vw) {
    // Only the right edge can widen a page: nothing left of 0 is scrollable.
    const over = (b) => b.right > vw + tol;
    for (const el of document.body.querySelectorAll('*')) {
      const b = el.getBoundingClientRect();
      if ((b.width === 0 && b.height === 0) || !over(b)) continue;
      const p = el.parentElement;
      if (p && p !== document.body && over(p.getBoundingClientRect())) {
        // the parent overflows too; report only if the parent is a clipper
        if (getComputedStyle(p).overflowX === 'visible') continue;
      }
      let a = el.parentElement, clipped = false;
      while (a && a !== document.body && a !== de) {
        const s = getComputedStyle(a);
        if (s.overflowX !== 'visible' || s.position === 'fixed') { clipped = true; break; }
        a = a.parentElement;
      }
      if (clipped || getComputedStyle(el).position === 'fixed') continue;
      const fig = el.closest('div[id^="fig-"]');
      out.overflowing.push({
        tag: el.tagName.toLowerCase(), id: el.id || null,
        cls: (typeof el.className === 'string' ? el.className : '').slice(0, 60) || null,
        in_figure: fig ? fig.id : null,
        // MathJax 3 draws glyphs with CSS, so take an equation's text from its
        // container (which carries the assistive MathML).
        text: ((el.closest('mjx-container') || el).textContent || '').replace(/\\s+/g, ' ').trim().slice(0, 70),
        left: Math.round(b.left * 10) / 10, right: Math.round(b.right * 10) / 10});
      if (out.overflowing.length >= 40) break;
    }
  }
  return out;
}
"""

DARK_JS_STATE = "() => document.body.classList.contains('quarto-dark')"

# Every colour a figure draws, and what it is drawn on, for the contrast report
# (see ``contrast_report``). For each figure (the containers MEASURE_JS finds,
# plus any hand-built <figure> outside them, such as the landing page's), it
# lists one item per colour use:
#
# * a Plotly figure's SVG: gridlines, zero lines, tick text, titles, shapes,
#   trace lines, fills, markers and text, annotations (text, box, border,
#   arrow), and, after a hover is triggered on it, the hover box, its text and
#   the spike line; plus its paper, and its mode bar's icons;
# * overlay labels (``OVERLAY_LABELS``), and the simplex's readout border,
#   slider track and slider ticks;
# * a figure's caption, where its colour is not the body text's.
#
# Each item is [role, kind, colour, background stack, halo, sample text], where
# kind is text, line or area; colour is the computed colour with its effective
# alpha (fill- or stroke-opacity times every ancestor's opacity); the stack
# runs from the page background up to the box directly behind the item (paper,
# plot area, an annotation's box, a label's own background), each as rgba; and
# halo is a label's first text-shadow colour. Python composites the stack and
# computes the contrast. Hover is triggered last, after everything else is
# read, and undone afterwards.
CONTRAST_JS = r"""
async ([overlaySel]) => {
  const frame = () => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
  const parse = (s) => {
    if (!s || s === 'none' || s === 'transparent' || s.startsWith('url(')) return null;
    let m = s.match(/^#([0-9a-f]{6})$/i);
    if (m) return [0, 2, 4].map(i => parseInt(m[1].slice(i, i + 2), 16)).concat([1]);
    m = s.match(/^rgba?\(([^)]+)\)/);
    if (m) {
      const p = m[1].split(/[\s,\/]+/).filter(Boolean).map(Number);
      return [p[0], p[1], p[2], p.length > 3 ? p[3] : 1];
    }
    m = s.match(/^color\(srgb\s+([^)]+)\)/);
    if (m) {
      const p = m[1].split(/[\s\/]+/).filter(Boolean).map(Number);
      return [p[0] * 255, p[1] * 255, p[2] * 255, p.length > 3 ? p[3] : 1];
    }
    return null;
  };
  const withAlpha = (c, a) => c ? [c[0], c[1], c[2], c[3] * a] : null;
  const pageBg = (() => {
    for (const el of [document.body, document.documentElement]) {
      const c = parse(getComputedStyle(el).backgroundColor);
      if (c && c[3] > 0) return [c[0], c[1], c[2], 1];
    }
    return [255, 255, 255, 1];
  })();
  const bodyColor = getComputedStyle(document.body).color;
  const center = (el) => { const b = el.getBoundingClientRect(); return [b.left + b.width / 2, b.top + b.height / 2]; };
  const inBox = (pt, b) => pt[0] >= b.left && pt[0] <= b.right && pt[1] >= b.top && pt[1] <= b.bottom;
  const hidden = (el, stop) => {
    for (let a = el; a && a !== stop; a = a.parentElement) {
      const s = getComputedStyle(a);
      if (s.display === 'none' || s.visibility === 'hidden') return true;
    }
    return false;
  };
  const opacityChain = (el, stop) => {
    let o = 1;
    for (let a = el; a && a !== stop; a = a.parentElement) o *= +getComputedStyle(a).opacity;
    return o;
  };
  const sample = (el) => (el.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 40);
  const haloOf = (s) => {
    const t = s.textShadow;
    if (!t || t === 'none') return null;
    const m = t.match(/rgba?\([^)]+\)|color\(srgb[^)]+\)/);
    return m ? parse(m[0]) : null;
  };

  // The figures: MEASURE_JS's containers, plus hand-built <figure>s outside them.
  const containers = [...document.querySelectorAll('div[id^="fig-"]')];
  document.querySelectorAll('.cell-output-display').forEach(d => {
    if (!d.closest('div[id^="fig-"]') && d.querySelector('.plotly-graph-div, img')) containers.push(d);
  });
  const set = new Set(containers);
  let handN = 0;
  document.querySelectorAll('figure').forEach(f => {
    if (![...set].some(c => c.contains(f))) { f.dataset.layoutFigure = 'figure-' + (++handN); containers.push(f); }
  });
  let cellN = 0;
  const figId = (c) => c.id || c.dataset.layoutFigure || ('cell-' + (++cellN));

  // One Plotly div: the layers behind a point (its paper, and the plot area's
  // own background if the point is in a plot area), and its SVG items. Plotly
  // draws no plot-area rect when plot_bgcolor equals the paper, so the plot
  // areas come from the layout, not the DOM.
  const plotlyLayers = (gd, pt) => {
    const fl = gd._fullLayout;
    const gb = gd.getBoundingClientRect();
    const paper = parse(getComputedStyle(gd.querySelector('svg.main-svg')).backgroundColor);
    const layers = paper && paper[3] > 0 ? [paper] : [];
    for (const k of Object.keys(fl._plots || {})) {
      const p = fl._plots[k], xa = p.xaxis, ya = p.yaxis;
      if (!xa || !ya) continue;
      const box = {left: gb.left + xa._offset, right: gb.left + xa._offset + xa._length,
                   top: gb.top + ya._offset, bottom: gb.top + ya._offset + ya._length};
      if (inBox(pt, box)) {
        const pc = parse(fl.plot_bgcolor);
        if (pc && pc[3] > 0) layers.push(pc);
        break;
      }
    }
    return layers;
  };
  const roleOf = (e) => {
    if (e.closest('defs, clipPath, .draglayer, .zoomlayer, .menulayer, .selectionlayer')) return null;
    if (e.closest('.hoverlayer')) {
      if (e.closest('.spikeline')) return 'spike line';
      if (e.tagName === 'text') return 'hover text';
      if (e.closest('.legendpoints')) return 'hover swatch';
      if (e.matches('.hovertext > path, .axistext > path, .legend rect.bg')) return 'hover box';
      return null;
    }
    if (e.closest('.annotation')) {
      if (e.closest('.annotation-arrow-g')) return 'annotation arrow';
      if (e.tagName === 'text') return 'annotation text';
      if (e.matches('rect.bg')) return 'annotation box';
      return null;
    }
    if (e.closest('.gridlayer, .minor-gridlayer')) return 'gridline';
    if (e.closest('.zerolinelayer, .zerolinelayer-above')) return 'zero line';
    if (e.tagName === 'text' && e.closest('.g-gtitle')) return 'title';
    if (e.tagName === 'text' && e.closest('[class*="title"]')) return 'axis title';
    if (e.tagName === 'text' && e.closest('[class*="tick"]')) return 'tick text';
    if (e.closest('.shapelayer')) return 'shape';
    if (e.closest('.legend')) return e.tagName === 'text' ? 'legend text' : 'legend';
    if (e.closest('.trace')) {
      if (e.matches('path.js-line')) return 'trace line';
      if (e.matches('path.js-fill')) return 'trace fill';
      if (e.tagName === 'text') return 'trace text';
      if (e.closest('.points')) return 'marker';
      return null;
    }
    if (/lines-(above|below)/.test(e.getAttribute('class') || '')) return 'axis line';
    return null;
  };
  const svgItems = (gd, hoverOnly) => {
    const out = [];
    const sel = hoverOnly ? '.hoverlayer path, .hoverlayer rect, .hoverlayer line, .hoverlayer text'
                          : 'svg.main-svg path, svg.main-svg rect, svg.main-svg line, svg.main-svg text, svg.main-svg circle';
    for (const e of gd.querySelectorAll(sel)) {
      if (!hoverOnly && e.closest('.hoverlayer')) continue;
      const role = roleOf(e);
      if (!role) continue;
      const b = e.getBoundingClientRect();
      if (b.width === 0 && b.height === 0) continue;
      if (hidden(e, gd)) continue;
      const s = getComputedStyle(e);
      const op = opacityChain(e, gd);
      const pt = center(e);
      let layers = plotlyLayers(gd, pt);
      // Text in an annotation or a hover box sits on that box.
      if (role === 'annotation text' || role === 'hover text') {
        const box = role === 'annotation text'
          ? e.closest('.annotation-text-g') && e.closest('.annotation-text-g').querySelector('rect.bg')
          : (e.closest('.hovertext, .axistext') ? e.closest('.hovertext, .axistext').querySelector(':scope > path')
             : e.closest('.legend') && e.closest('.legend').querySelector('rect.bg'));
        if (box) {
          const bs = getComputedStyle(box);
          const bf = withAlpha(parse(bs.fill), +bs.fillOpacity * opacityChain(box, gd));
          if (bf && bf[3] > 0) layers = layers.concat([bf]);
        }
      }
      const txt = e.tagName === 'text';
      // A path with no fill of its own (a gridline, an arrow's shaft) computes
      // to SVG's default black fill, which paints nothing on a line: only a
      // fill set on the element or an ancestor counts.
      let filled = txt;
      for (let a = e; !filled && a && a !== gd; a = a.parentElement) filled = !!(a.style && a.style.fill) || a.hasAttribute('fill');
      const fill = filled ? withAlpha(parse(s.fill), +s.fillOpacity * op) : null;
      const stroke = parseFloat(s.strokeWidth) > 0 ? withAlpha(parse(s.stroke), +s.strokeOpacity * op) : null;
      // Names for the fill and the stroke of shapes that have both.
      const asFill = {'annotation box': 'annotation box', 'hover box': 'hover box', 'marker': 'marker',
                      'trace fill': 'trace fill', 'hover swatch': 'hover swatch',
                      'annotation arrow': 'annotation arrowhead'};
      const asStroke = {'annotation box': 'annotation border', 'hover box': 'hover border',
                        'marker': 'marker outline', 'trace fill': 'trace fill edge'};
      if (fill && fill[3] > 0) {
        out.push([txt ? role : (asFill[role] || role + ' fill'), txt ? 'text' : 'area', fill, layers, null,
                  txt ? sample(e) : '']);
      }
      if (stroke && stroke[3] > 0 && !txt) out.push([asStroke[role] || role, 'line', stroke, layers, null, '']);
    }
    return out;
  };

  const figs = [];
  const hoverTargets = [];
  for (const c of containers) {
    const id = figId(c);
    const items = [];
    const gds = [...c.querySelectorAll('.plotly-graph-div')];
    for (const gd of gds) {
      if (!gd._fullLayout) continue;
      const paper = parse(getComputedStyle(gd.querySelector('svg.main-svg')).backgroundColor);
      if (paper && paper[3] > 0) items.push(['paper', 'area', paper, [], null, '']);
      items.push(...svgItems(gd, false));
      // The mode bar (shown on hover, so its opacity is ignored here).
      const mb = gd.querySelector('.modebar');
      if (mb && !hidden(mb, gd)) {
        const grp = mb.querySelector('.modebar-group');
        const mbg = grp ? parse(getComputedStyle(grp).backgroundColor) : null;
        const icon = mb.querySelector('.modebar-btn:not(.active) path');
        const layers = plotlyLayers(gd, [-1e6, -1e6]).concat(mbg && mbg[3] > 0 ? [mbg] : []);
        if (icon) {
          const s = getComputedStyle(icon);
          items.push(['mode bar icon', 'area', withAlpha(parse(s.fill), +s.fillOpacity), layers, null, '']);
        }
        if (mbg && mbg[3] > 0) items.push(['mode bar', 'area', mbg, plotlyLayers(gd, [-1e6, -1e6]), null, '']);
      }
      if (gd._fullLayout.hovermode !== false) hoverTargets.push([id, gd]);
    }
    // HTML overlay labels and the simplex's other HTML scaffolding.
    // What an HTML element sits on: the Plotly figure, where its centre is over
    // the plot div (labels are siblings of the plot, not inside it), then any
    // background of its own or of an ancestor inside the figure.
    const gd0 = gds[0];
    const htmlLayers = (el, self = true) => {
      const pt = center(el);
      let layers = [];
      if (gd0 && gd0._fullLayout && inBox(pt, gd0.getBoundingClientRect())) layers = plotlyLayers(gd0, pt);
      const chain = [];
      for (let a = self ? el : el.parentElement; a && a !== c.parentElement; a = a.parentElement) {
        const bg = parse(getComputedStyle(a).backgroundColor);
        if (bg && bg[3] > 0) chain.unshift(withAlpha(bg, opacityChain(a, c.parentElement)));
      }
      return layers.concat(chain);
    };
    for (const el of c.querySelectorAll(overlaySel)) {
      const b = el.getBoundingClientRect();
      if (b.width === 0 || b.height === 0 || hidden(el, c.parentElement)) continue;
      const s = getComputedStyle(el);
      const op = opacityChain(el, c.parentElement);
      if (op === 0) continue;
      const cls = el.classList;
      const role = cls.contains('simplex-contour-label') ? 'contour label'
        : cls.contains('simplex-readout') ? 'readout text'
        : cls.contains('simplex-landmark') ? 'slider landmark label'
        : cls.contains('simplex-q-label') ? 'slider Q label'
        : cls.contains('simplex-thumb-label') ? 'slider thumb label' : 'overlay label';
      // A label's own background is what it sits on, not a colour it draws.
      const layers = htmlLayers(el);
      items.push([role, 'text', withAlpha(parse(s.color), op), layers, haloOf(s), sample(el)]);
      if (role === 'readout text') {
        const bc = withAlpha(parse(s.borderTopColor), op);
        if (bc && parseFloat(s.borderTopWidth) > 0) items.push(['readout border', 'line', bc, htmlLayers(el, false), null, '']);
        const bg = parse(s.backgroundColor);
        if (bg && bg[3] > 0) items.push(['readout box', 'area', withAlpha(bg, op), htmlLayers(el, false), null, '']);
      }
      if (role === 'contour label') {
        const bg = parse(s.backgroundColor);
        if (bg && bg[3] > 0) items.push(['contour label box', 'area', withAlpha(bg, op), htmlLayers(el, false), null, '']);
      }
    }
    for (const wrap of c.querySelectorAll('.simplex-slider-wrap')) {
      const layers = htmlLayers(wrap);
      const tr = parse(getComputedStyle(wrap, '::before').backgroundColor);
      if (tr) items.push(['slider track', 'line', tr, layers, null, '']);
      for (const t of wrap.querySelectorAll('.simplex-tick')) {
        const s = getComputedStyle(t);
        items.push(['slider tick', 'area', parse(s.backgroundColor), layers, null, '']);
        items.push(['slider tick ring', 'line', parse(s.borderTopColor), layers, null, '']);
      }
    }
    for (const cap of c.querySelectorAll('figcaption')) {
      const s = getComputedStyle(cap);
      if (s.color === bodyColor || hidden(cap, c.parentElement)) continue;
      items.push(['caption', 'text', withAlpha(parse(s.color), opacityChain(cap, c.parentElement)),
                  htmlLayers(cap), haloOf(s), sample(cap)]);
    }
    figs.push({id, items});
  }

  // Hover: one point per Plotly figure, its box read, then undone. The hover
  // is sent as a cursor position (over a point of the first hoverable trace),
  // as a mouse would, so the figure's own hovermode draws it: a list of points
  // would get plotly.js's per-point labels whatever the hovermode.
  for (const [id, gd] of hoverTargets) {
    const fd = gd._fullData || [];
    const ci = fd.findIndex(t => t.visible === true && t.hoverinfo !== 'skip' && t.x && t.x.length > 0 &&
                                (t.mode || '').match(/lines|markers/));
    if (ci < 0 || !window.Plotly || !Plotly.Fx) continue;
    const t = fd[ci];
    const sp = (t.xaxis || 'x') + (t.yaxis || 'y');
    const pl = gd._fullLayout._plots[sp];
    if (!pl) continue;
    const pn = Math.floor((t.x.length - 1) * 0.6);
    try {
      Plotly.Fx.hover(gd, {xpx: pl.xaxis.c2p(pl.xaxis.d2c(t.x[pn])), ypx: pl.yaxis.c2p(pl.yaxis.d2c(t.y[pn]))}, sp);
      await frame();
      const items = svgItems(gd, true);
      figs.find(f => f.id === id).items.push(...items);
    } catch (e) {}
    try { Plotly.Fx.unhover(gd); } catch (e) {}
    await frame();
  }
  return {page_bg: pageBg, figures: figs};
}
"""

# Pin a figure's plot to the top of the viewport, for a crop that can be
# compared pixel for pixel with the same plot from another build. In place, a
# plot's pixels depend on where it sits on the page, not only on what is in it:
# Chrome rasterizes the page in tiles, and moving content by a few pixels (text
# above it changing height, say) moves the tile seams across it and changes a
# row or a patch of anti-aliased pixels. Even an unchanged image differs. So the
# plot (each media element, at its measured size) is taken out of the flow and
# fixed at the viewport's top edge, at a whole-pixel left edge and on the page's
# background colour, which puts it in the same place for every build. Returns
# its box in viewport pixels, or null if it does not fit in the viewport (the
# caller then crops it in place). `unpin` restores it.
PIN_JS = """
(id) => {
  const ms = [...document.querySelectorAll(`[data-layout-media="${id}"]`)];
  if (!ms.length) return null;
  const bs = ms.map(m => m.getBoundingClientRect());
  const L = Math.min(...bs.map(b => b.left)), T = Math.min(...bs.map(b => b.top));
  const W = Math.max(...bs.map(b => b.right)) - L, H = Math.max(...bs.map(b => b.bottom)) - T;
  const vw = document.documentElement.clientWidth;
  if (W > vw || H > innerHeight) return null;
  const x0 = Math.min(Math.max(0, Math.round(L)), Math.floor(vw - W));
  const bg = getComputedStyle(document.body).backgroundColor;
  ms.forEach((m, i) => {
    const b = bs[i];
    m.dataset.layoutSaved = m.getAttribute('style') || '';
    m.style.cssText += `;position:fixed !important;left:${x0 + b.left - L}px !important;` +
      `top:${b.top - T}px !important;width:${b.width}px !important;height:${b.height}px !important;` +
      `margin:0 !important;max-width:none !important;z-index:2147483647 !important;background:${bg} !important;`;
  });
  return {left: x0, top: 0, right: x0 + W, bottom: H};
}
"""
UNPIN_JS = """
(id) => {
  document.querySelectorAll(`[data-layout-media="${id}"]`).forEach(m => {
    if (m.dataset.layoutSaved === undefined) return;
    m.setAttribute('style', m.dataset.layoutSaved);
    delete m.dataset.layoutSaved;
  });
}
"""


# --------------------------------------------------------------------------- #
#  One page load
# --------------------------------------------------------------------------- #
@dataclass
class Load:
    page: str
    width: int
    mode: str
    data: dict = field(default_factory=dict)
    console_errors: list[str] = field(default_factory=list)
    failures: list[str] = field(default_factory=list)
    contrast: dict = field(default_factory=dict)


def _switch_to_dark(page) -> None:
    """Click the navbar's colour-scheme toggle, opening a collapsed navbar first."""
    toggle = page.locator("header .quarto-color-scheme-toggle").first
    opened = False
    if not toggle.is_visible():
        page.locator("header .navbar-toggler").first.click()
        opened = True
        toggle.wait_for(state="visible", timeout=5000)
    toggle.click()
    page.wait_for_function(DARK_JS_STATE, timeout=5000)
    if opened:
        page.locator("header .navbar-toggler").first.click()
        page.wait_for_function(
            "() => !document.querySelector('header .navbar-collapse.show, header .navbar-collapse.collapsing')",
            timeout=5000)
    page.mouse.move(0, 0)
    page.evaluate("() => new Promise(r => setTimeout(r, 300))")


def _shoot(page, load: Load, out: Path, figs: list[dict], col: dict | None, scroll_w: int) -> None:
    """Save each figure (framed by the column) and its plot alone."""
    page.add_style_tag(content="#quarto-header, .headroom { visibility: hidden !important; }")
    (out / "figures").mkdir(parents=True, exist_ok=True)
    (out / "plots").mkdir(parents=True, exist_ok=True)
    for f in figs:
        ink = f["ink"]
        if not ink:
            continue
        stem = f"{load.page}_{f['id']}_{load.width}_{load.mode}.png"
        left = min(ink["left"], col["left"]) if col else ink["left"]
        right = max(ink["right"], col["right"]) if col else ink["right"]
        x0, x1 = max(0, left - 8), min(scroll_w, right + 8)
        clip = dict(x=round(x0), y=round(ink["top"] - 8),
                    width=round(x1 - x0), height=round(ink["bottom"] - ink["top"] + 16))
        page.screenshot(path=str(out / "figures" / stem), clip=clip, full_page=True)
        pinned = page.evaluate(PIN_JS, f["id"])
        if pinned:
            clip = dict(x=pinned["left"], y=0, width=round(pinned["right"] - pinned["left"]),
                        height=round(pinned["bottom"]))
            page.screenshot(path=str(out / "plots" / stem), clip=clip)
            page.evaluate(UNPIN_JS, f["id"])
            continue
        p = f["plot"]                      # too big to pin: crop it where it is
        if p and p["right"] > p["left"]:
            x0, x1 = max(0, p["left"]), min(scroll_w, p["right"])
            clip = dict(x=round(x0), y=round(p["top"]),
                        width=round(x1) - round(x0), height=round(p["bottom"]) - round(p["top"]))
            if clip["width"] > 0 and clip["height"] > 0:
                page.screenshot(path=str(out / "plots" / stem), clip=clip, full_page=True)


def measure(browser, base_url: str, name: str, path: str, width: int, mode: str,
            out: Path, shots: bool) -> Load:
    load = Load(name, width, mode)
    ctx = browser.new_context(viewport={"width": width, "height": VIEWPORT_HEIGHT},
                              device_scale_factor=1, color_scheme="light")
    page = ctx.new_page()
    def on_console(m):
        if m.type == "error":
            url = (m.location or {}).get("url", "")
            load.console_errors.append(m.text[:300] + (f" [{url[:200]}]" if url else ""))
    page.on("console", on_console)
    page.on("pageerror", lambda e: load.console_errors.append(f"pageerror: {str(e)[:300]}"))
    try:
        page.goto(base_url + path, wait_until="load", timeout=60000)
        try:
            page.wait_for_load_state("networkidle", timeout=20000)
        except Exception:
            pass
        page.mouse.move(0, 0)
        settled = settle_failures(page.evaluate(SETTLE_JS))
        if mode == "dark":
            _switch_to_dark(page)
            settled += [f for f in settle_failures(page.evaluate(SETTLE_JS)) if f not in settled]
        load.failures += settled
        load.data = page.evaluate(MEASURE_JS, [TOLERANCE_PX, OVERLAY_LABELS])
        if shots:
            _shoot(page, load, out, load.data["figures"], load.data["column"], load.data["scrollWidth"])
        # Last: it triggers a hover on each Plotly figure.
        load.contrast = page.evaluate(CONTRAST_JS, [OVERLAY_LABELS])
    finally:
        ctx.close()

    d = load.data
    if mode == "dark" and not d.get("dark"):
        load.failures.append("dark mode did not switch on")
    load.failures += width_failures(d)
    if d["mathjax2_scripts"] or d["mathjax_svg"]:
        load.failures.append(f"MathJax 2 on the page ({len(d['mathjax2_scripts'])} script(s), "
                             f"{d['mathjax_svg']} .MathJax_SVG)")
    if len(d["plotly_scripts"]) > 1:
        load.failures.append(f"plotly.js loaded {len(d['plotly_scripts'])} times")
    return load


def width_failures(d: dict) -> list[str]:
    """The checks that depend on the viewport width: the page is no wider than the
    viewport, and every figure's plot, caption and overlay labels lie inside the
    text column."""
    out = []
    if d["scrollWidth"] > d["viewport"]:
        out.append(f"page is {d['scrollWidth']} px wide in a {d['viewport']} px viewport")
    col = d["column"]
    for f in d["figures"]:
        if f["plot_outside"]:
            out.append(f"{f['id']}: plot outside the column")
        if f["caption_outside"]:
            out.append(f"{f['id']}: caption outside the column")
        if f["labels_outside"]:
            worst = max(max(col["left"] - x["left"], x["right"] - col["right"]) for x in f["labels_outside"])
            names = ", ".join(repr(x["text"]) for x in f["labels_outside"][:4])
            out.append(f"{f['id']}: {len(f['labels_outside'])} overlay label(s) outside the column, "
                       f"by up to {worst:.1f} px ({names})")
    return out


def bands(widths: list[int], step: int) -> str:
    """Sorted widths as runs: [620, 630, 640, 700] (step 10) -> "620–640, 700"."""
    runs: list[list[int]] = []
    for w in sorted(widths):
        if runs and w - runs[-1][-1] == step:
            runs[-1].append(w)
        else:
            runs.append([w])
    return ", ".join(f"{r[0]}–{r[-1]}" if len(r) > 1 else f"{r[0]}" for r in runs)


# Quarto's saved colour-scheme choice: "alternate" is the dark theme.
DARK_INIT_JS = "try { localStorage.setItem('quarto-color-scheme', 'alternate'); } catch (e) {}"
LIGHT_INIT_JS = "try { localStorage.removeItem('quarto-color-scheme'); } catch (e) {}"


def sweep(browser, base_url: str, name: str, path: str, widths, mode: str = "light") -> list[dict]:
    """Load one page afresh at each width, in one mode, and apply the width checks.

    One browser context per page and mode, so plotly.js and MathJax come from
    its HTTP cache after the first load; each width is a new page. Dark mode is
    the saved choice in localStorage, set before each load (see the module
    docstring). Returns, per width, the viewport and column widths and the
    failures.
    """
    ctx = browser.new_context(viewport={"width": widths[0], "height": VIEWPORT_HEIGHT},
                              device_scale_factor=1, color_scheme="light")
    ctx.add_init_script(DARK_INIT_JS if mode == "dark" else LIGHT_INIT_JS)
    rows = []
    try:
        for w in widths:
            page = ctx.new_page()
            page.set_viewport_size({"width": w, "height": VIEWPORT_HEIGHT})
            errors: list[str] = []
            page.on("pageerror", lambda e: errors.append(f"pageerror: {str(e)[:300]}"))
            try:
                page.goto(base_url + path, wait_until="load", timeout=60000)
                page.mouse.move(0, 0)
                settled = settle_failures(page.evaluate(SETTLE_JS))
                d = page.evaluate(MEASURE_JS, [TOLERANCE_PX, OVERLAY_LABELS])
            finally:
                page.close()
            col = d["column"]
            fails = settled + width_failures(d)
            if bool(d.get("dark")) != (mode == "dark"):
                fails.insert(0, f"loaded in {'dark' if d.get('dark') else 'light'} mode, not {mode}")
            rows.append(dict(width=w, mode=mode, column=round(col["right"] - col["left"], 1) if col else None,
                             scrollWidth=d["scrollWidth"], failures=fails, errors=errors,
                             figures={f["id"]: dict(plot=f["plot"], caption=f["caption"], labels=f["labels"],
                                                    labels_outside=f["labels_outside"])
                                      for f in d["figures"]}))
    finally:
        ctx.close()
    return rows


def sweep_markdown(results: dict[str, list[dict]], step: int) -> str:
    lines = ["", "## Width sweep", "",
             f"Fresh loads every {step} px, in each mode, measurements only.", ""]
    for name, rows in results.items():
        bad = [r for r in rows if r["failures"]]
        lines.append(f"{name}: {len(rows)} widths, {rows[0]['width']}–{rows[-1]['width']} px: "
                     + ("all pass" if not bad else f"{len(bad)} fail"))
        kinds: dict[str, list[int]] = {}
        for r in bad:
            for x in r["failures"]:
                kind = x.split(" by up to")[0].split(" (")[0]
                kind = kind if "page is" not in kind else "page wider than the viewport"
                kinds.setdefault(kind, []).append(r["width"])
        for kind, ws in kinds.items():
            cols = [r["column"] for r in rows if r["width"] in ws]
            lines.append(f"- {kind}: viewport {bands(ws, step)} px (column {min(cols):.1f}–{max(cols):.1f} px)")
        errs = sorted({e for r in rows for e in r["errors"]})
        lines += [f"- page error: `{e}`" for e in errs]
        lines.append("")
    lines += ["Per width (failures only):", ""]
    for name, rows in results.items():
        for r in rows:
            for x in r["failures"]:
                lines.append(f"- {name} {r['width']} (column {r['column']}): {x}")
    return "\n".join(lines) + "\n"


def _edges(f: dict) -> dict:
    return {k: (None if f[k] is None else (round(f[k]["left"], 1), round(f[k]["right"], 1),
                                           round(f[k]["bottom"] - f[k]["top"], 1)))
            for k in ("plot", "drawn", "caption")}


def resize_check(browser, base_url: str, name: str, path: str, loads: list[Load],
                 out: Path, shots: bool) -> tuple[list[str], list[str]]:
    """Resize one page down through the widths and back, as a reader turning a tablet does.

    Loads the page (light mode) at the widest width, steps the viewport down
    through every other width and back up again, and at each step compares
    every figure's plot and caption (left and right edges, and height) with a
    fresh load at that width; for a Plotly figure, also the SVG plotly.js drew,
    which can come out a different size from its div. A figure that does not
    come back to its fresh layout -- a width that ratchets down, say -- is a
    failure. Back at the widest width, each plot is cropped again
    (``plots-resized/``) and pixel-diffed against the fresh load's crop.
    Returns (log lines, failures).
    """
    fresh = {l.width: l.data for l in loads if l.page == name and l.mode == loads[0].mode}
    ws = sorted(fresh, reverse=True)
    steps = ws + ws[-2::-1]
    log, failures = [f"sequence: {' → '.join(map(str, steps))} px ({loads[0].mode})"], []
    ctx = browser.new_context(viewport={"width": steps[0], "height": VIEWPORT_HEIGHT},
                              device_scale_factor=1, color_scheme="light")
    page = ctx.new_page()
    try:
        page.goto(base_url + path, wait_until="load", timeout=60000)
        try:
            page.wait_for_load_state("networkidle", timeout=20000)
        except Exception:
            pass
        page.mouse.move(0, 0)
        failures += [f"resize, first load ({steps[0]} px): {f}"
                     for f in settle_failures(page.evaluate(SETTLE_JS))]
        if loads[0].mode == "dark":
            _switch_to_dark(page)
        for i, w in enumerate(steps):
            if i:
                page.set_viewport_size({"width": w, "height": VIEWPORT_HEIGHT})
                page.wait_for_timeout(700)          # plotly.js debounces its resize by 100 ms
                failures += [f"resize, step {i + 1} ({w} px): {f}"
                             for f in settle_failures(page.evaluate(SETTLE_JS))]
            d = page.evaluate(MEASURE_JS, [TOLERANCE_PX, OVERLAY_LABELS])
            ref = {f["id"]: _edges(f) for f in fresh[w]["figures"]}
            bad = []
            for f in d["figures"]:
                e = _edges(f)
                r = ref.get(f["id"])
                if r is None:
                    continue
                for k in ("plot", "drawn", "caption"):
                    if e[k] and r[k] and any(abs(a - b) > TOLERANCE_PX for a, b in zip(e[k], r[k])):
                        bad.append(f"{f['id']} {k} {e[k][0]}–{e[k][1]} (h {e[k][2]}) "
                                   f"vs fresh {r[k][0]}–{r[k][1]} (h {r[k][2]})")
            log.append(f"step {i + 1}, {w} px: " + ("matches a fresh load" if not bad else "; ".join(bad)))
            failures += [f"resize, step {i + 1} ({w} px): {b}" for b in bad]
        if shots:
            (out / "plots-resized").mkdir(parents=True, exist_ok=True)
            page.add_style_tag(content="#quarto-header, .headroom { visibility: hidden !important; }")
            res = []
            for f in page.evaluate(MEASURE_JS, [TOLERANCE_PX, OVERLAY_LABELS])["figures"]:
                stem = f"{name}_{f['id']}_{steps[-1]}_{loads[0].mode}.png"
                pinned = page.evaluate(PIN_JS, f["id"])
                if not pinned:
                    continue
                clip = dict(x=pinned["left"], y=0, width=round(pinned["right"] - pinned["left"]),
                            height=round(pinned["bottom"]))
                page.screenshot(path=str(out / "plots-resized" / stem), clip=clip)
                page.evaluate(UNPIN_JS, f["id"])
                if (out / "plots" / stem).exists():
                    r = _diff_pair(out / "plots-resized" / stem, out / "plots" / stem)
                    res.append(f"{f['id']}: {r}")
                    if r != "identical":
                        failures.append(f"resize, back at {steps[-1]} px: {f['id']} plot {r}")
            if res:
                log.append(f"back at {steps[-1]} px, plot pixels against the fresh load: " + "; ".join(res))
    finally:
        ctx.close()
    return log, failures


# --------------------------------------------------------------------------- #
#  Contrast: each figure's colours in dark mode, against light mode
# --------------------------------------------------------------------------- #
# The brand's data colours (blogkit.brand_plotly: HERO, SECONDARY, ACCENT). A
# colour use is data if its colour, alpha aside, is one of these; everything
# else a figure draws is scaffolding.
DATA_COLORS = {"#7575f7": "periwinkle", "#84cc16": "lime", "#f4511e": "orange"}
SCAFFOLD_TOLERANCE = 0.10      # scaffolding keeps its light-mode contrast within 10%
TEXT_MIN_CONTRAST = 4.5        # WCAG 2 AA, normal text
OVERLAPS = (1, 5, 20, 50)      # stacked copies of a faint line, for the overlap table
FAINT_ALPHA = 0.25             # a line at or below this alpha is reported with its overlaps


def composite(fg, bg) -> tuple[int, int, int]:
    """``fg`` (r, g, b, alpha in 0-1) drawn over the opaque ``bg`` (r, g, b), in sRGB,
    rounded to 8 bits per channel as the browser paints it (so ink at 55% on
    white is #828285, 3.83:1, not the unrounded 3.82:1)."""
    a = fg[3] if len(fg) > 3 else 1.0
    return tuple(int(a * f + (1 - a) * b + 0.5) for f, b in zip(fg[:3], bg[:3]))


def flatten(page_bg, layers) -> tuple[float, float, float]:
    """The opaque colour of the page background with ``layers`` drawn over it in order."""
    c = tuple(page_bg[:3])
    for layer in layers:
        c = composite(layer, c)
    return c


def relative_luminance(rgb) -> float:
    def lin(v):
        v /= 255.0
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (lin(float(v)) for v in rgb[:3])
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_ratio(a, b) -> float:
    """WCAG 2 contrast ratio of two opaque colours, 1 to 21."""
    la, lb = relative_luminance(a), relative_luminance(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def hex_of(rgb) -> str:
    return "#" + "".join(f"{min(255, max(0, round(v))):02x}" for v in rgb[:3])


def color_label(rgba) -> str:
    """``#rrggbb``, with `` @alpha`` when the colour is not opaque."""
    if rgba is None:
        return "-"
    a = rgba[3] if len(rgba) > 3 else 1.0
    return hex_of(rgba) + ("" if a >= 0.9995 else f" @{a:.3g}")


def color_class(rgba, role: str = "") -> str:
    """'data' for a brand data colour (at any alpha); 'page text' for a caption,
    which is the page's text (the theme's, or its own) rather than something the
    figure draws; else 'scaffolding'."""
    if role == "caption":
        return "page text"
    return "data" if hex_of(rgba) in DATA_COLORS else "scaffolding"


def evaluate_item(page_bg, item) -> dict:
    """One colour use from CONTRAST_JS, with its background flattened and its contrast."""
    role, kind, fg, layers, halo, text = item
    bg = flatten(page_bg, layers)
    out = dict(role=role, kind=kind, cls=color_class(fg, role), fg=color_label(fg), bg=hex_of(bg),
               alpha=fg[3], contrast=contrast_ratio(composite(fg, bg), bg), text=text,
               halo=color_label(halo) if halo else None)
    out["halo_matches_bg"] = None if not halo else hex_of(composite(halo, bg)) == hex_of(bg)
    # The most contrast anything can have on this background (white or black on it).
    out["max_contrast"] = max(contrast_ratio((255, 255, 255), bg), contrast_ratio((0, 0, 0), bg))
    if kind == "line" and fg[3] <= FAINT_ALPHA:
        out["overlaps"] = [contrast_ratio(composite((*fg[:3], 1 - (1 - fg[3]) ** n), bg), bg) for n in OVERLAPS]
    return out


def contrast_flags(light: dict | None, dark: dict | None) -> list[str]:
    """What the report flags for one colour use (the light and dark evaluations)."""
    if not light or not dark:
        return ["no counterpart in " + ("dark" if light else "light") + " mode"]
    flags = []
    if light["cls"] == "scaffolding":
        change = dark["contrast"] / light["contrast"] - 1
        # Ink or black on white (16.95:1, 21:1) has more contrast than anything
        # can have on the dark page (15.91:1, white on #222): at that maximum,
        # dark mode has kept all the contrast it can.
        at_max = dark["contrast"] >= dark["max_contrast"] - 0.005 and change < 0
        if abs(change) > SCAFFOLD_TOLERANCE and not at_max:
            flags.append(f"scaffolding contrast {change:+.0%}")
    if dark["kind"] == "text" and dark["contrast"] < TEXT_MIN_CONTRAST <= light["contrast"]:
        flags.append(f"text below {TEXT_MIN_CONTRAST}:1")
    if dark["halo_matches_bg"] is False:
        flags.append("halo ≠ background")
    return flags


def contrast_rows(loads: list[Load]) -> list[dict]:
    """Every colour use in dark mode, paired with the same element in light mode.

    Pairs the light and dark loads of each page at each width; within a figure
    an element is matched by its role and its order among elements of that
    role (the two loads have the same DOM). Identical pairs are merged across
    elements and widths, with a count and the widths they occur at.
    """
    by = {(l.page, l.width, l.mode): l for l in loads if l.contrast}
    rows: dict[tuple, dict] = {}
    for (page, width, mode), light in by.items():
        dark = by.get((page, width, "dark"))
        if mode != "light" or dark is None:
            continue
        lfigs = {f["id"]: f["items"] for f in light.contrast["figures"]}
        dfigs = {f["id"]: f["items"] for f in dark.contrast["figures"]}
        for fid in dict.fromkeys(list(lfigs) + list(dfigs)):
            def keyed(items, page_bg):
                seen: dict[str, int] = {}
                out = {}
                for it in items or []:
                    n = seen[it[0]] = seen.get(it[0], -1) + 1
                    out[(it[0], n)] = evaluate_item(page_bg, it)
                return out
            L = keyed(lfigs.get(fid), light.contrast["page_bg"])
            D = keyed(dfigs.get(fid), dark.contrast["page_bg"])
            per_width: dict[tuple, int] = {}
            for k in dict.fromkeys(list(L) + list(D)):
                l, d = L.get(k), D.get(k)
                ref = l or d
                key = (page, fid, ref["role"], ref["cls"], ref["kind"],
                       l and l["fg"], l and l["bg"], l and l["halo"],
                       d and d["fg"], d and d["bg"], d and d["halo"])
                per_width[key] = per_width.get(key, 0) + 1
                if key not in rows:
                    rows[key] = dict(page=page, figure=fid, role=ref["role"], cls=ref["cls"], kind=ref["kind"],
                                     light=l, dark=d, flags=contrast_flags(l, d), widths=set(), count=0,
                                     text=(l or d)["text"])
            for key, n in per_width.items():
                rows[key]["widths"].add(width)
                rows[key]["count"] = max(rows[key]["count"], n)
    return list(rows.values())


def _ratio(e: dict | None) -> str:
    return "-" if not e else f"{e['contrast']:.2f}"


def _on(e: dict | None) -> str:
    if not e:
        return "-"
    halo = f", halo {e['halo']}" if e.get("halo") else ""
    return f"`{e['fg']}` on `{e['bg']}`{halo}"


def contrast_failures(rows: list[dict], published: set[str]) -> list[str]:
    """One failure for each flagged row on a published page (``published``:
    page names); a flag on a draft is reported only."""
    return [f"contrast: {r['page']} {r['figure']} {r['role']}: {'; '.join(r['flags'])} "
            f"({_ratio(r['light'])} → {_ratio(r['dark'])})"
            for r in rows if r["flags"] and r["page"] in published]


def contrast_markdown(rows: list[dict], widths: list[int], published: set[str] | None = None) -> str:
    """The contrast report: one table per page and figure, then the flags.
    A flag on a page in ``published`` fails the run (all pages, if None)."""
    if not rows:
        return ""
    lines = ["", "## Contrast in dark mode, against light mode", "",
             "WCAG 2 contrast of each colour a figure draws against what it is drawn on (the page, the "
             "figure's paper or plot area, an annotation's or label's own box), the colour composited "
             "at its effective alpha. A row merges identical elements; `n` is how many per load. "
             f"Flags: scaffolding more than {SCAFFOLD_TOLERANCE:.0%} off its light-mode contrast "
             "(unless it is lower only because it already has the most contrast its background allows); "
             f"text below {TEXT_MIN_CONTRAST}:1 in dark mode but not in light; a halo not the colour "
             "of the background behind it. A flag on a published page fails the run; on a draft it "
             "is reported only.", ""]
    all_w = set(widths)
    for page in dict.fromkeys(r["page"] for r in rows):
        lines += [f"### {page}", ""]
        for fid in dict.fromkeys(r["figure"] for r in rows if r["page"] == page):
            mine = [r for r in rows if r["page"] == page and r["figure"] == fid]
            lines += [f"{fid}:", "",
                      "| role | class | light | contrast | dark | contrast | change | widths | n | flags |",
                      "|:--|:--|:--|--:|:--|--:|--:|:--|--:|:--|"]
            for r in mine:
                l, d = r["light"], r["dark"]
                change = f"{d['contrast'] / l['contrast'] - 1:+.0%}" if l and d else "-"
                ws = "all" if r["widths"] >= all_w else ", ".join(map(str, sorted(r["widths"], reverse=True)))
                what = r["role"] + (f" ({r['text']!r})" if r["text"] and r["kind"] == "text" and r["count"] == 1 else "")
                lines.append(f"| {what} | {r['cls']} | {_on(l)} | {_ratio(l)} | {_on(d)} | {_ratio(d)} "
                             f"| {change} | {ws} | {r['count']} | {'; '.join(r['flags'])} |")
            lines.append("")
        faint = [r for r in rows if r["page"] == page and r["light"] and r["light"].get("overlaps")]
        if faint:
            lines += ["Faint lines: contrast of n stacked copies, at alpha 1 − (1 − a)ⁿ "
                      f"(n = {', '.join(map(str, OVERLAPS))}), light → dark. (The browser stacks "
                      "copies one at a time, rounding each to 8 bits, so many copies come out a "
                      "little lower: 50 of post 1's paths are 5.68:1 on white, not 5.77.)", ""]
            for r in faint:
                lo = " / ".join(f"{c:.2f}" for c in r["light"]["overlaps"])
                do = " / ".join(f"{c:.2f}" for c in r["dark"]["overlaps"]) if r["dark"] and r["dark"].get("overlaps") else "-"
                lines.append(f"- {r['figure']} {r['role']} `{r['light']['fg']}`: {lo} → {do}")
            lines.append("")
    flagged = [r for r in rows if r["flags"]]
    lines += [f"Flagged: {len(flagged)} row(s).", ""]
    for r in flagged:
        draft = published is not None and r["page"] not in published
        lines.append(f"- {r['page']} {r['figure']} {r['role']}: {'; '.join(r['flags'])} "
                     f"({_ratio(r['light'])} → {_ratio(r['dark'])})"
                     + (" (draft: reported only)" if draft else " (fails the run)"))
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------- #
#  Reports
# --------------------------------------------------------------------------- #
def _e(r: dict | None) -> str:
    if not r:
        return "-"
    return f"{r['left']:.1f}–{r['right']:.1f} ({r['right'] - r['left']:.1f})"


def summary_markdown(loads: list[Load]) -> str:
    lines: list[str] = []
    for name in dict.fromkeys(l.page for l in loads):
        mine = [l for l in loads if l.page == name]
        lines += [f"## {name}", "",
                  "| width | mode | scrollWidth | column | mjx-container | .MathJax_SVG "
                  "| MathJax 2 scripts | plotly.js scripts | console errors | failures |",
                  "|--:|:--|--:|:--|--:|--:|--:|--:|--:|:--|"]
        for l in mine:
            d = l.data
            lines.append(
                f"| {l.width} | {l.mode} | {d['scrollWidth']} | {_e(d['column'])} | {d['mjx_container']} "
                f"| {d['mathjax_svg']} | {len(d['mathjax2_scripts'])} | {len(d['plotly_scripts'])} "
                f"| {len(l.console_errors)} | {len(l.failures)} |")
        figs = list(dict.fromkeys(f["id"] for l in mine for f in l.data["figures"]))
        lines += ["", "Figures, light mode (plot | caption; left–right (width), page px). "
                  "`!` = outside the column; `*` = dark mode's edges differ.", ""]
        widths = list(dict.fromkeys(l.width for l in mine))
        lines.append("| figure | " + " | ".join(f"{w}" for w in widths) + " |")
        lines.append("|:--|" + "|".join(":--" for _ in widths) + "|")
        for fid in figs:
            cells = []
            for w in widths:
                by_mode = {l.mode: next((f for f in l.data["figures"] if f["id"] == fid), None)
                           for l in mine if l.width == w}
                f = by_mode.get("light") or next(iter(by_mode.values()))
                if f is None:
                    cells.append("-")
                    continue
                differs = len({json.dumps([[round(r[k], 1) for k in ("left", "right")] if r else None
                                           for r in (g["plot"], g["caption"])])
                               for g in by_mode.values() if g}) > 1
                cells.append(f"{_e(f['plot'])}{'!' if f['plot_outside'] else ''} \\| "
                             f"{_e(f['caption'])}{'!' if f['caption_outside'] else ''}"
                             f"{' *' if differs else ''}")
            lines.append(f"| {fid} | " + " | ".join(cells) + " |")
        past = []
        for l in mine:
            c = l.data["column"]
            for f in l.data["figures"]:
                k = f["ink"]
                if c and k and (k["left"] < c["left"] - TOLERANCE_PX or k["right"] > c["right"] + TOLERANCE_PX):
                    past.append(f"- {l.width} {l.mode}: {f['id']} reaches {k['left']:.1f}–{k['right']:.1f} "
                                f"(column {c['left']:.1f}–{c['right']:.1f})")
        if past:
            lines += ["", "Figure content (any HTML in the figure, e.g. overlay labels) past the column, "
                      "whether or not it is clipped:", ""] + past
        over = [(l, o) for l in mine for o in l.data.get("overflowing", [])]
        if over:
            lines += ["", "Wider than the viewport, because of:", ""]
            seen = set()
            for l, o in over:
                key = (l.width, l.mode, o["tag"], o["id"], o["cls"], o["text"])
                if key in seen:
                    continue
                seen.add(key)
                lines.append(f"- {l.width} {l.mode}: `<{o['tag']}{' #' + o['id'] if o['id'] else ''}"
                             f"{' .' + o['cls'] if o['cls'] else ''}>` {o['left']}–{o['right']}"
                             f"{' in ' + o['in_figure'] if o['in_figure'] else ''}: {o['text']!r}")
        errs = sorted({e for l in mine for e in l.console_errors})
        if errs:
            lines += ["", "Console errors (all widths and modes):", ""] + [f"- `{e}`" for e in errs]
        fails = [(l, x) for l in mine for x in l.failures]
        if fails:
            lines += ["", "Failures:", ""] + [f"- {l.width} {l.mode}: {x}" for l, x in fails]
        lines.append("")
    return "\n".join(lines)


def contact_sheet(out: Path, name: str, loads: list[Load]) -> Path | None:
    from PIL import Image, ImageDraw, ImageFont
    mine = [l for l in loads if l.page == name]
    cols = [(l.width, l.mode) for l in mine]
    figs = list(dict.fromkeys(f["id"] for l in mine for f in l.data["figures"]))
    if not figs:
        return None
    target = 420                                       # cell width cap; phones at 1:1
    grid: dict[tuple[str, int, str], Image.Image] = {}
    for fid in figs:
        for w, m in cols:
            p = out / "figures" / f"{name}_{fid}_{w}_{m}.png"
            if p.exists():
                im = Image.open(p).convert("RGB")
                s = min(1.0, target / im.width)
                grid[(fid, w, m)] = im.resize((max(1, round(im.width * s)), max(1, round(im.height * s))),
                                              Image.LANCZOS) if s < 1 else im
    if not grid:
        return None
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial.ttf", 15)
    except OSError:
        font = ImageFont.load_default()
    gap, head = 12, 28
    col_w = [max((grid[(f, w, m)].width for f in figs if (f, w, m) in grid), default=60) for w, m in cols]
    row_h = [max((grid[(f, w, m)].height for w, m in cols if (f, w, m) in grid), default=40) + head
             for f in figs]
    W = sum(col_w) + gap * (len(cols) + 1)
    H = head + sum(row_h) + gap * (len(figs) + 1)
    sheet = Image.new("RGB", (W, H), (200, 200, 205))
    draw = ImageDraw.Draw(sheet)
    x = gap
    for (w, m), cw in zip(cols, col_w):
        draw.text((x, 6), f"{w} px · {m}", fill=(0, 0, 0), font=font)
        x += cw + gap
    y = head + gap
    for f, rh in zip(figs, row_h):
        draw.text((gap, y), f, fill=(0, 0, 0), font=font)
        x = gap
        for (w, m), cw in zip(cols, col_w):
            im = grid.get((f, w, m))
            if im is not None:
                sheet.paste(im, (x, y + head))
            x += cw + gap
        y += rh + gap
    path = out / f"{name}_contact.png"
    sheet.save(path, optimize=True)
    return path


def _diff_pair(p: Path, q: Path, mask: Path | None = None) -> str:
    """'identical', or how image ``p`` differs from reference ``q`` (mask of changes to ``mask``)."""
    import numpy as np
    from PIL import Image
    a, b = Image.open(p).convert("RGB"), Image.open(q).convert("RGB")
    if a.size != b.size:
        return f"size differs: {a.size} vs reference {b.size}"
    d = np.abs(np.asarray(a, dtype=np.int16) - np.asarray(b, dtype=np.int16))
    changed = d.max(axis=2) > 0
    n = int(changed.sum())
    if not n:
        return "identical"
    if mask is not None:
        Image.fromarray(np.where(changed, 255, 0).astype(np.uint8)).save(mask)
    return f"{n} pixel(s) differ (max channel delta {int(d.max())})"


def diff_against(out: Path, ref: Path) -> list[tuple[str, str]]:
    """(crop name, result) for every plots/ crop present in both runs."""
    results = []
    (out / "plots-diff").mkdir(exist_ok=True)
    for p in sorted((out / "plots").glob("*.png")):
        q = ref / "plots" / p.name
        if not q.exists():
            results.append((p.name, "no reference"))
            continue
        results.append((p.name, _diff_pair(p, q, out / "plots-diff" / p.name)))
    return results


# --------------------------------------------------------------------------- #
#  Main
# --------------------------------------------------------------------------- #
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Layout checks on the built site, in headless Chromium.")
    ap.add_argument("--pages", nargs="+", metavar="PAGE",
                    help="post slugs, post folders or .qmd files, or site-relative .html paths "
                         "(default: every non-draft post)")
    ap.add_argument("--site", type=Path, default=REPO_ROOT / "_site", help="built site (default: _site)")
    ap.add_argument("--out", type=Path, default=REPO_ROOT / "_layout" / "latest",
                    help="output folder (default: _layout/latest)")
    ap.add_argument("--widths", nargs="+", type=int, default=list(WIDTHS))
    ap.add_argument("--modes", nargs="+", choices=MODES, default=list(MODES))
    ap.add_argument("--no-screenshots", action="store_true", help="measure only")
    ap.add_argument("--diff-against", type=Path, metavar="DIR",
                    help="an earlier run's folder: pixel-diff each plot crop against it")
    ap.add_argument("--no-resize-check", action="store_true",
                    help="skip resizing each page down through the widths and back")
    ap.add_argument("--sweep", action="store_true",
                    help="also load each page at every width from 320 to 1440 px in 10 px steps "
                         "(in each of --modes, measurements only); takes several minutes per mode")
    ap.add_argument("--sweep-only", action="store_true", help="run only the width sweep")
    args = ap.parse_args(argv)

    from playwright.sync_api import sync_playwright

    specs = args.pages or default_pages(REPO_ROOT)
    pages = [page_path(s) for s in specs]
    missing = [p for _, p in pages if not (args.site / p).is_file()]
    if missing:
        ap.error(f"not in {args.site}: {missing[0]} (render the site first)")
    out = args.out
    out.mkdir(parents=True, exist_ok=True)

    loads: list[Load] = []
    resized: dict[str, tuple[list[str], list[str]]] = {}
    swept: dict[str, list[dict]] = {}
    with SiteServer(args.site) as srv, sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            if args.sweep or args.sweep_only:
                for name, path in pages:
                    for m in args.modes:
                        key = f"{name} ({m})"
                        swept[key] = sweep(browser, srv.url, name, path, list(SWEEP_WIDTHS), m)
                        bad = [r["width"] for r in swept[key] if r["failures"]]
                        print(f"{key} sweep: " + ("ok" if not bad else f"fails at {bands(bad, 10)} px"),
                              file=sys.stderr)
            for name, path in ([] if args.sweep_only else pages):
                for w in args.widths:
                    for m in args.modes:
                        load = measure(browser, srv.url, name, path, w, m, out, not args.no_screenshots)
                        loads.append(load)
                        status = "ok" if not load.failures else f"{len(load.failures)} failure(s)"
                        print(f"{name} {w} {m}: scrollWidth {load.data['scrollWidth']}, "
                              f"mjx {load.data['mjx_container']}, MathJax_SVG {load.data['mathjax_svg']}, "
                              f"plotly.js {len(load.data['plotly_scripts'])}: {status}", file=sys.stderr)
            if not args.no_resize_check and len(args.widths) > 1 and not args.sweep_only:
                for name, path in pages:
                    log, fails = resize_check(browser, srv.url, name, path, loads, out,
                                              not args.no_screenshots)
                    resized[name] = (log, fails)
                    print(f"{name} resize check: {'ok' if not fails else f'{len(fails)} failure(s)'}",
                          file=sys.stderr)
        finally:
            browser.close()

    (out / "measurements.json").write_text(json.dumps(
        [dict(page=l.page, width=l.width, mode=l.mode, console_errors=l.console_errors,
              failures=l.failures, **l.data) for l in loads], indent=1))
    if swept:
        (out / "sweep.json").write_text(json.dumps(swept, indent=1))
    crows = contrast_rows(loads)
    if loads:
        (out / "contrast.json").write_text(json.dumps(
            dict(loads=[dict(page=l.page, width=l.width, mode=l.mode, **l.contrast) for l in loads],
                 rows=[dict(r, widths=sorted(r["widths"])) for r in crows]), indent=1))
    published = {name for name, path in pages if is_published(path)}
    md = summary_markdown(loads) if loads else ""
    md += contrast_markdown(crows, args.widths, published)
    if swept:
        md += sweep_markdown(swept, 10)
    if resized:
        md += "\n## Resize check\n"
        for name, (log, fails) in resized.items():
            md += f"\n{name}:\n\n" + "\n".join(f"- {x}" for x in log) + "\n"
    if not args.no_screenshots and loads:
        sheets = [contact_sheet(out, n, loads) for n, _ in pages]
        md += "\nContact sheets: " + ", ".join(str(s.relative_to(out)) for s in sheets if s) + "\n"
    if args.diff_against:
        res = diff_against(out, args.diff_against)
        md += f"\n## Plot pixel diff against {args.diff_against}\n\n" + "\n".join(
            f"- {n}: {r}" for n, r in res) + "\n"
    (out / "summary.md").write_text(md)
    print(md)

    failures = [(l, f) for l in loads for f in l.failures]
    failures += [(None, f) for _, fails in resized.values() for f in fails]
    failures += [(None, f) for rows in swept.values() for r in rows for f in r["failures"]]
    for f in contrast_failures(crows, published):
        failures.append((None, f))
        print(f, file=sys.stderr)
    n_sweep = sum(len(rows) for rows in swept.values())
    print(f"{len(failures)} failure(s) in {len(loads)} page load(s), the resize check"
          + (f" and {n_sweep} sweep load(s)" if swept else "") + f"; output in {out}", file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
