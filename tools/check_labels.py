#!/usr/bin/env python3
"""Label audit of every figure on the built site, in the page's font or in Libre Baskerville.

Usage::

    uv run python tools/check_labels.py                       # both fonts, five widths, light and dark
    uv run python tools/check_labels.py --sweep               # plus every 10 px from 360 to 1280
    uv run python tools/check_labels.py --fonts libre --pages shannons-demon --widths 390
    uv run python tools/check_labels.py --sweep --jobs 6 --out _layout/libre

Why: the figures' font stack is ``Baskerville, 'Libre Baskerville', Georgia,
serif`` (``blogkit/brand_plotly.py`` ``FONT``, the same stack as the body in
``theme/fonts.scss``). On a Mac or an iPhone the first name is Apple's
Baskerville, and every figure has been laid out and checked with it. Everyone
else (Windows, Android, Linux) gets Libre Baskerville, the web font the page
loads from Google Fonts, which sets the same text about 30% wider. This tool
draws each figure both ways and reports which labels collide.

It serves ``_site/`` (build it first) like ``check_layout.py`` and loads each
page in headless Chromium in each of two fonts:

* ``page``: as served. On macOS that is Apple's Baskerville (the report says
  which font each figure's text was drawn in, so on another system it shows
  what ``page`` meant there).
* ``libre``: as on a device without Apple's Baskerville. Before any script
  runs, an init script wraps plotly.js's drawing functions (``newPlot``,
  ``react``, ``relayout``, ``restyle``, ``update``, ``addFrames``,
  ``animate``) so that every font family naming Baskerville, in the figure's
  data, layout, template and every later edit (blogkit's compact and dark
  switches included), becomes ``'Libre Baskerville', Georgia, serif``, the
  stack a browser falls back to; and it holds plotly.js back (the script tag
  blogkit's loader adds) until the page's own Libre Baskerville faces, from
  the Google Fonts stylesheet the page imports, have loaded. So each figure
  is first drawn where the page draws it, and Plotly measures and places its
  text in Libre from the start: the state of a reader whose browser has the
  font cached. A plotly.js script tag in the HTML itself (Stranded's) cannot
  be held, since the scripts after it need Plotly at once; a figure drawn
  before the faces load is marked, and if it draws text of its own the run
  fails (the simplex draws none: every label of it is MathJax HTML). HTML
  figure text (the simplex's) gets the same stack from a style rule added
  before the page loads. Only figure text changes: the body text keeps the
  page's font, and MathJax keeps its own fonts (it sets them on its glyphs;
  this tool never touches them).

  Not modelled: a first visit, where Plotly may draw before the web font has
  arrived, measuring its text in the next font of the stack (Georgia, or on
  Android the system serif), and the glyphs then swap to Libre Baskerville
  without Plotly placing them again.

Each load is checked: ``document.fonts`` must hold loaded Libre Baskerville
faces, no font family in any figure's full layout or data may still name
Baskerville, and Chromium's own record of the fonts it drew each text node
with (``CSS.getPlatformFontsForNode``, over the DevTools protocol) is tallied,
glyph by glyph, per figure. A load where Libre did not render fails the run.

What it measures, per figure, at each width, mode and font. Every text the
figure draws is a label: Plotly's annotations, axis and figure titles, tick
labels, legend and colorbar text, trace text, and the simplex's HTML overlay
labels (``check_layout.OVERLAY_LABELS``). Each label is measured by its INK,
not its line box: for SVG text, each character's glyph bounds (from the canvas
``measureText`` of that character in that character's computed font) placed at
the character's position in the drawn text (``getStartPositionOfChar``,
through the text's screen transform, rotation included), plus a bridge across
each gap between neighbouring glyphs on a line, so a line threading a word
space still counts as crossing the label; for MathJax, each glyph (``mjx-c``)
measured the same way in MathJax's own font, on the baseline its box gives
and at its box's scale (the box itself, the glyph's TeX height, depth and
advance, for a rotated label). Each label is then measured against:

* every other label of the figure;
* every drawn line: trace lines, error bars, shapes with a visible stroke,
  annotation arrows (an annotation's own arrow is skipped), zero lines and
  axis lines, each read from its drawn SVG path, mapped to the screen, clipped
  to its clip path, and widened by half its stroke width;
* every marker (its drawn outline, and its inside when filled; an outline in
  the paper colour is not seen, so its visible edge is its fill), and the
  simplex's slider dots;
* the figure's edge: the Plotly div, or for an HTML overlay label the figure
  block (``div#fig-…``).

Gridlines and filled areas are not targets: labels sit on them by design.
Lines drawn at an effective opacity of at most 0.25 (``FAINT_ALPHA``: the
simplex's faint contours, a cloud of sample paths) are counted separately as
faint contacts, and so are the simplex's overlay labels against lines (they
carry a paper-coloured halo that erases the line behind them, by design; its
contour labels sit on their curves and are skipped). Clearance is in CSS px;
negative is the depth of an overlap.

* collision: clearance under ``COLLIDE_PX`` (0.5 px: the ink touches or
  overlaps on screen);
* tight: under ``TIGHT_PX`` (2 px), reported as a watch list;
* leaves the figure: ink past the figure's edge (clearance under 0).

Plotly also rotates tick labels when they would not fit side by side; the
report lists each rotation, since it is the same crowding in another form.

Widths: 1440, 1180, 820, 390 and 360 px (``check_layout.WIDTHS``), in light and
dark mode; ``--sweep`` adds every 10 px from 360 to 1280 (``--sweep-widths``).
Dark mode is the reader's saved choice, set in localStorage before the load.
Loads run in ``--jobs`` worker processes, each with its own browser.

What it writes, under ``--out`` (default ``_layout/libre/``, git-ignored):
``labels.json`` (every load), ``report.md`` (problems by figure and font,
with the widths where each occurs, the font evidence and the rotated ticks),
and ``shots/``: for each figure with a problem, its worst case in that font
next to the other font at the same width and mode, the label outlined in red
and the contact marked.

It exits 1 if Libre Baskerville did not render in ``libre`` mode, or if any
label collides with something or leaves its figure in the ``page`` font (the
figures as checked so far); collisions in Libre Baskerville are reported, and
fail the run only with ``--strict``. Needs network access (plotly.js, MathJax
and Google Fonts load from their CDNs). Setup, once::

    uv sync && uv run playwright install chromium
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import multiprocessing as mp
import os
import sys
import time
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_layout import (  # noqa: E402
    DARK_INIT_JS, LIGHT_INIT_JS, OVERLAY_LABELS, REPO_ROOT, SETTLE_JS, VIEWPORT_HEIGHT, WIDTHS,
    SiteServer, bands, default_pages, page_path,
)

FONTS = ("page", "libre")
FONT_NAMES = {"page": "the page's font", "libre": "Libre Baskerville"}
MODES = ("light", "dark")
SWEEP = (360, 1280, 10)
LIBRE_STACK = "'Libre Baskerville', Georgia, serif"
COLLIDE_PX = 0.5
TIGHT_PX = 2.0
FAINT_ALPHA = 0.25


# --------------------------------------------------------------------------- #
#  In-page JavaScript
# --------------------------------------------------------------------------- #
# Runs before any page script in --fonts libre: every figure is drawn in Libre
# Baskerville (see the module docstring). Records what it loaded in
# window.__libre.
FORCE_LIBRE_JS = r"""
(() => {
  const STACK = %s;
  const isFamilyKey = k => k === 'family' || /\.family$/.test(k);
  // a stack that names Baskerville itself (not only "Libre Baskerville")
  const namesBaskerville = v => typeof v === 'string' && /(^|,)\s*["']?Baskerville["']?\s*(,|$)/i.test(v);
  const fixVal = v => namesBaskerville(v) ? STACK : v;
  const seen = new WeakSet();
  function fix(o, depth) {
    if (!o || typeof o !== 'object' || depth > 60 || ArrayBuffer.isView(o) || seen.has(o)) return;
    if (typeof Node !== 'undefined' && o instanceof Node) return;
    seen.add(o);
    if (Array.isArray(o)) {
      if (o.length && (o[0] === null || typeof o[0] !== 'object')) return;   // data, not settings
      o.forEach(x => fix(x, depth + 1));
      return;
    }
    for (const k of Object.keys(o)) {
      const v = o[k];
      if (isFamilyKey(k)) o[k] = Array.isArray(v) ? v.map(fixVal) : fixVal(v);
      else if (v && typeof v === 'object') fix(v, depth + 1);
    }
  }
  const fixArgs = args => {
    if (typeof args[1] === 'string' && isFamilyKey(args[1]))
      args[2] = Array.isArray(args[2]) ? args[2].map(fixVal) : fixVal(args[2]);
    for (let i = 1; i < args.length; i++) fix(args[i], 0);
  };
  window.__libre = {stack: STACK, wrapped: false, ready: false, gated: 0, early: 0, loads: null};
  let ready = null;
  const fontsReady = () => ready || (ready = (async () => {
    const t0 = performance.now();
    while (performance.now() - t0 < 15000
           && ![...document.fonts].some(f => /Libre Baskerville/.test(f.family)))
      await new Promise(r => setTimeout(r, 50));
    const specs = ['400 16px', 'italic 400 16px', '700 16px', 'italic 700 16px'];
    const got = await Promise.all(specs.map(s =>
      document.fonts.load(`${s} "Libre Baskerville"`, 'Abfgφ−0123').catch(() => [])));
    window.__libre.loads = specs.map((s, i) => ({spec: s, faces: got[i].length}));
    window.__libre.ready = true;
  })());
  fontsReady();
  // Hold plotly.js back until the faces have loaded, so that each figure's
  // first draw happens where the page puts it (a slower CDN, in effect), and
  // in Libre Baskerville. A script tag in the HTML itself cannot be held (the
  // inline scripts after it need Plotly at once): see wrap.
  const gate = orig => function (node, ...rest) {
    if (node && node.nodeName === 'SCRIPT' && /plotly/i.test(node.src || '') && !window.__libre.ready) {
      window.__libre.gated++;
      fontsReady().then(() => orig.call(this, node, ...rest));
      return node;
    }
    return orig.call(this, node, ...rest);
  };
  Node.prototype.appendChild = gate(Node.prototype.appendChild);
  Node.prototype.insertBefore = gate(Node.prototype.insertBefore);
  function wrap(P) {
    if (!P || P.__libreWrapped) return;
    P.__libreWrapped = true;
    for (const name of ['newPlot', 'react']) {
      const orig = P[name];
      if (typeof orig !== 'function') continue;
      // Never delayed (a page's own scripts may act on the figure as soon as
      // newPlot returns): a figure drawn before the faces loaded is marked, and
      // the audit fails it if it draws any text (see AUDIT_JS).
      P[name] = function (...args) {
        fixArgs(args);
        if (!window.__libre.ready) {
          window.__libre.early++;
          const gd = typeof args[0] === 'string' ? document.getElementById(args[0]) : args[0];
          if (gd) gd.__libreEarly = true;
        }
        return orig.apply(P, args);
      };
    }
    for (const name of ['relayout', 'restyle', 'update', 'addFrames', 'animate', 'addTraces']) {
      const orig = P[name];
      if (typeof orig !== 'function') continue;
      P[name] = function (...args) { fixArgs(args); return orig.apply(P, args); };
    }
    window.__libre.wrapped = true;
  }
  let P0;
  Object.defineProperty(window, 'Plotly', {configurable: true, enumerable: true,
    get() { return P0; }, set(v) { P0 = v; try { wrap(v); } catch (e) { console.error(e); } }});
  const css = `.simplex-scale, .plotly-graph-div { font-family: ${STACK} !important; }`;
  const add = () => { const s = document.createElement('style'); s.textContent = css;
                      (document.head || document.documentElement).appendChild(s); };
  if (document.documentElement) add(); else document.addEventListener('readystatechange', add, {once: true});
})();
""" % json.dumps(LIBRE_STACK)


# Measures every figure on the page (see the module docstring). Returns, per
# figure, each label's hits under TIGHT_PX and its three nearest neighbours,
# and the font evidence. Tags each element that holds a label's text with
# data-la="<figure>:<label>" for the DevTools font query.
AUDIT_JS = r"""
async (opts) => {
  const TIGHT = opts.tight, FAINT = opts.faint, REACH = 40;
  const frame = () => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
  await document.fonts.ready; await frame(); await new Promise(r => setTimeout(r, 250)); await frame();

  const cv = document.createElement('canvas').getContext('2d');
  cv.textBaseline = 'alphabetic';
  const inkCache = new Map();
  const glyph = (ch, font) => {
    const k = font + '\u0001' + ch;
    let g = inkCache.get(k);
    if (!g) { cv.font = font; const m = cv.measureText(ch);
      g = {l: -m.actualBoundingBoxLeft, r: m.actualBoundingBoxRight, t: -m.actualBoundingBoxAscent,
           b: m.actualBoundingBoxDescent, A: m.fontBoundingBoxAscent};
      inkCache.set(k, g); }
    return g;
  };
  const fontOf = cs => `${cs.fontStyle} ${cs.fontWeight} ${cs.fontSize} ${cs.fontFamily}`;
  const alphaOf = c => { const m = /rgba?\(([^)]+)\)/.exec(c || ''); if (!m) return c === 'none' ? 0 : 1;
    const p = m[1].split(/[ ,\/]+/).filter(Boolean); return p.length > 3 ? parseFloat(p[3]) : 1; };
  const chainOpacity = el => { let o = 1; for (let e = el; e && e.nodeType === 1; e = e.parentElement) {
    const v = parseFloat(getComputedStyle(e).opacity); if (!isNaN(v)) o *= v; } return o; };
  const xf = (M, x, y) => [M.a * x + M.c * y + M.e, M.b * x + M.d * y + M.f];
  const boxOf = pts => ({l: Math.min(...pts.map(p => p[0])), r: Math.max(...pts.map(p => p[0])),
                         t: Math.min(...pts.map(p => p[1])), b: Math.max(...pts.map(p => p[1]))});
  const union = rs => rs.length ? {l: Math.min(...rs.map(r => r.l)), r: Math.max(...rs.map(r => r.r)),
                                   t: Math.min(...rs.map(r => r.t)), b: Math.max(...rs.map(r => r.b))} : null;
  const r1 = v => Math.round(v * 10) / 10;

  // ---- label ink ----
  function svgPieces(t) {
    const n = t.getNumberOfChars();
    if (!n) return [];
    const M = t.getScreenCTM();
    if (!M) return [];
    const owners = [];
    const tw = document.createTreeWalker(t, NodeFilter.SHOW_TEXT);
    for (let nd; (nd = tw.nextNode());) for (let i = 0; i < nd.data.length; i++) owners.push([nd.data[i], nd.parentElement]);
    if (owners.length !== n) { const r = t.getBoundingClientRect(); return [{l: r.left, r: r.right, t: r.top, b: r.bottom}]; }
    const axisAligned = Math.abs(M.b) < 1e-6 && Math.abs(M.c) < 1e-6;
    const chars = [];
    for (let i = 0; i < n; i++) {
      const [ch, el] = owners[i];
      if (/[\s​]/.test(ch)) { chars.push(null); continue; }
      const g = glyph(ch, fontOf(getComputedStyle(el)));
      if (!(g.r > g.l) || !(g.b > g.t)) { chars.push(null); continue; }
      const p = t.getStartPositionOfChar(i);
      const box = boxOf([[g.l, g.t], [g.r, g.t], [g.l, g.b], [g.r, g.b]].map(([x, y]) => xf(M, p.x + x, p.y + y)));
      box.line = el.closest('tspan.line') || t;
      chars.push(box);
    }
    const pieces = chars.filter(Boolean);
    if (axisAligned) {                      // bridges across the gaps between glyphs on a line
      let prev = null;
      for (const c of chars) {
        if (!c) continue;
        if (prev && prev.line === c.line && c.l > prev.r) {
          const top = Math.max(prev.t, c.t), bot = Math.min(prev.b, c.b);
          if (bot > top) pieces.push({l: prev.r, r: c.l, t: top, b: bot, bridge: true});
        }
        prev = c;
      }
    }
    return pieces.map(({l, r, t, b, bridge}) => ({l, r, t, b, bridge: !!bridge}));
  }
  // A MathJax glyph (mjx-c) is drawn by its ::before: its padding is the glyph's
  // TeX height, advance and depth, so the box's top + height is the baseline.
  // The ink is the glyph's canvas bounds in MathJax's font, at the box's scale
  // (a CSS-scaled figure); when the canvas font does not match the advance (the
  // font not available to canvas) or the label is rotated, the TeX box itself.
  function mjxPiece(c, rotated) {
    const r = c.getBoundingClientRect();
    if (!(r.width > 0 && r.height > 0)) return null;
    const box = {l: r.left, r: r.right, t: r.top, b: r.bottom};
    const bs = getComputedStyle(c, '::before');
    const m = /^"(.+)"$/.exec(bs.content || '');
    const pt = parseFloat(bs.paddingTop) || 0, pb = parseFloat(bs.paddingBottom) || 0, pr = parseFloat(bs.paddingRight) || 0;
    if (!m || rotated || pt + pb <= 0 || pr <= 0) return box;
    const k = r.height / (pt + pb);
    const font = fontOf(getComputedStyle(c));
    cv.font = font;
    const adv = cv.measureText(m[1]).width;
    if (Math.abs(adv - pr) > 0.15 * pr) return box;
    const g = glyph(m[1], font), base = r.top + pt * k;
    return {l: r.left + g.l * k, r: r.left + g.r * k, t: base + g.t * k, b: base + g.b * k};
  }
  function htmlPieces(el) {
    const mm = /^matrix\(([^)]+)\)/.exec(getComputedStyle(el).transform || '');
    const rotated = !!mm && mm[1].split(',').map(Number).some((v, i) => (i === 1 || i === 2) && Math.abs(v) > 1e-6);
    const mj = [...el.querySelectorAll('mjx-c')].map(c => mjxPiece(c, rotated)).filter(Boolean);
    if (mj.length) return mj;
    const out = [];
    const tw = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    for (let nd; (nd = tw.nextNode());) {
      if (nd.parentElement.closest('mjx-assistive-mml')) continue;
      const font = fontOf(getComputedStyle(nd.parentElement));
      for (let i = 0; i < nd.data.length; i++) {
        const ch = nd.data[i];
        if (/[\s​]/.test(ch)) continue;
        const rg = document.createRange(); rg.setStart(nd, i); rg.setEnd(nd, i + 1);
        const cell = rg.getBoundingClientRect(); const g = glyph(ch, font);
        if (!cell.width || !(g.r > g.l)) continue;
        const base = cell.top + g.A;
        out.push({l: cell.left + g.l, r: cell.left + g.r, t: base + g.t, b: base + g.b});
      }
    }
    return out;
  }

  // ---- drawn lines and markers ----
  function clipBox(el) {
    let box = null;
    for (let e = el; e && e.nodeType === 1; e = e.parentElement) {
      const cp = e.getAttribute('clip-path');
      const m = cp && /url\(["']?#([^"')]+)["']?\)/.exec(cp);
      if (!m) continue;
      const clip = document.getElementById(m[1]);
      const rect = clip && clip.querySelector('rect');
      const M = e.getScreenCTM && e.getScreenCTM();
      if (!rect || !M) continue;
      const x = rect.x.baseVal.value, y = rect.y.baseVal.value, w = rect.width.baseVal.value, h = rect.height.baseVal.value;
      const r = boxOf([[x, y], [x + w, y], [x, y + h], [x + w, y + h]].map(([a, b]) => xf(M, a, b)));
      box = box ? {l: Math.max(box.l, r.l), r: Math.min(box.r, r.r), t: Math.max(box.t, r.t), b: Math.min(box.b, r.b)} : r;
    }
    return box;
  }
  function subpaths(p) {
    const d = p.getAttribute('d');
    const M = p.getScreenCTM();
    if (!d || !M) return [];
    if (/^[MmLlHhVvZz0-9eE.,\s+-]*$/.test(d)) {
      const toks = d.match(/[MmLlHhVvZz]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?/g) || [];
      const out = []; let cmd = 'M', x = 0, y = 0, sx = 0, sy = 0, cur = null, i = 0;
      while (i < toks.length) {
        const tk = toks[i];
        if (/^[MmLlHhVvZz]$/.test(tk)) { cmd = tk; i++;
          if (cmd === 'Z' || cmd === 'z') { if (cur) cur.push(xf(M, sx, sy)); x = sx; y = sy; }
          continue; }
        const v = +tk;
        if (cmd === 'M' || cmd === 'm') {
          const nx = cmd === 'm' ? x + v : v, ny = cmd === 'm' ? y + +toks[i + 1] : +toks[i + 1];
          x = nx; y = ny; i += 2; cur = [xf(M, x, y)]; out.push(cur); sx = x; sy = y; cmd = cmd === 'm' ? 'l' : 'L';
        } else if (cmd === 'L' || cmd === 'l') {
          x = cmd === 'l' ? x + v : v; y = cmd === 'l' ? y + +toks[i + 1] : +toks[i + 1]; i += 2;
          if (cur) cur.push(xf(M, x, y));
        } else if (cmd === 'H' || cmd === 'h') { x = cmd === 'h' ? x + v : v; i++; if (cur) cur.push(xf(M, x, y)); }
        else if (cmd === 'V' || cmd === 'v') { y = cmd === 'v' ? y + v : v; i++; if (cur) cur.push(xf(M, x, y)); }
        else i++;
      }
      return out;
    }
    const L = p.getTotalLength();
    const n = Math.min(3000, Math.max(12, Math.ceil(L)));
    const pts = [];
    for (let k = 0; k <= n; k++) { const q = p.getPointAtLength(L * k / n); pts.push(xf(M, q.x, q.y)); }
    return [pts];
  }
  function clipSeg(a, b, R) {               // Liang-Barsky: the part of AB inside R, or null
    if (!R) return [a, b];
    let t0 = 0, t1 = 1; const dx = b[0] - a[0], dy = b[1] - a[1];
    const P = [-dx, dx, -dy, dy], Q = [a[0] - R.l, R.r - a[0], a[1] - R.t, R.b - a[1]];
    for (let k = 0; k < 4; k++) {
      if (P[k] === 0) { if (Q[k] < 0) return null; continue; }
      const t = Q[k] / P[k];
      if (P[k] < 0) { if (t > t1) return null; if (t > t0) t0 = t; } else { if (t < t0) return null; if (t < t1) t1 = t; }
    }
    return [[a[0] + t0 * dx, a[1] + t0 * dy], [a[0] + t1 * dx, a[1] + t1 * dy]];
  }
  const ptRect = (x, y, R) => Math.hypot(Math.max(R.l - x, 0, x - R.r), Math.max(R.t - y, 0, y - R.b));
  const ptSeg = (p, a, b) => { const vx = b[0] - a[0], vy = b[1] - a[1], L = vx * vx + vy * vy;
    let u = L ? ((p[0] - a[0]) * vx + (p[1] - a[1]) * vy) / L : 0; u = Math.max(0, Math.min(1, u));
    return [Math.hypot(p[0] - a[0] - u * vx, p[1] - a[1] - u * vy), [a[0] + u * vx, a[1] + u * vy]]; };
  // Clearance from segment AB to rectangle R: the gap, or minus the depth the
  // segment reaches inside R. Returns [clearance, contact point].
  function segRect(a, b, R) {
    const inside = clipSeg(a, b, R);
    if (inside) {
      let best = -1, at = inside[0];
      for (let k = 0; k <= 8; k++) {
        const x = inside[0][0] + (inside[1][0] - inside[0][0]) * k / 8, y = inside[0][1] + (inside[1][1] - inside[0][1]) * k / 8;
        const dep = Math.min(x - R.l, R.r - x, y - R.t, R.b - y);
        if (dep > best) { best = dep; at = [x, y]; }
      }
      return [-best, at];
    }
    let best = [ptRect(a[0], a[1], R), a];
    const d2 = ptRect(b[0], b[1], R); if (d2 < best[0]) best = [d2, b];
    for (const c of [[R.l, R.t], [R.r, R.t], [R.r, R.b], [R.l, R.b]]) {
      const [d, q] = ptSeg(c, a, b); if (d < best[0]) best = [d, q];
    }
    return best;
  }
  const inPoly = (x, y, pts) => { let c = false;
    for (let i = 0, j = pts.length - 1; i < pts.length; j = i++) {
      const [xi, yi] = pts[i], [xj, yj] = pts[j];
      if ((yi > y) !== (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi) + xi) c = !c; }
    return c; };

  const norm = c => { cv.fillStyle = '#010203'; cv.fillStyle = c; return cv.fillStyle; };
  function targetsOf(gd, fl) {
    const T = [];
    const paper = norm(fl.paper_bgcolor || '#fff');
    const groups = [
      // a trace with a zorder is drawn in its own layer (scatterlayer2, 3, ...)
      ['[class*="scatterlayer"] path.js-line', 'line'], ['.errorbars path', 'error bar'],
      ['[class*="scatterlayer"] path.point', 'marker'], ['.shapelayer path', 'shape'],
      ['.annotation-arrow-g path', 'arrow'], ['path.zl', 'zero line'],
      ['path.xlines-above, path.ylines-above, path.xlines-below, path.ylines-below', 'axis line'],
    ];
    const seenEl = new Set();
    for (const [sel, kind] of groups) for (const p of gd.querySelectorAll(sel)) {
      if (seenEl.has(p)) continue; seenEl.add(p);
      const cs = getComputedStyle(p);
      if (cs.visibility === 'hidden' || cs.display === 'none') continue;
      const sw = parseFloat(cs.strokeWidth) || 0;
      const sA = cs.stroke === 'none' ? 0 : alphaOf(cs.stroke) * parseFloat(cs.strokeOpacity);
      const fA = cs.fill === 'none' ? 0 : alphaOf(cs.fill) * parseFloat(cs.fillOpacity);
      const filled = (kind === 'marker' || kind === 'arrow') && fA > 0;
      // a marker's outline in the paper colour is not seen: its edge is its fill
      const stroked = sw > 0 && sA > 0 && !(kind === 'marker' && filled && norm(cs.stroke) === paper);
      if (!stroked && !filled) continue;
      const op = chainOpacity(p) * Math.max(stroked ? sA : 0, filled ? fA : 0);
      if (op <= 0.001) continue;
      let name = kind, owner = null;
      const tg = p.closest('g.trace'); const tr = tg && tg.__data__ && tg.__data__[0] && tg.__data__[0].trace;
      if (tr) name = kind === 'marker'
        ? `marker ${p.__data__ && p.__data__.i !== undefined ? p.__data__.i : '?'} of "${tr.name || 'trace ' + tr.index}"`
        : `${kind} "${tr.name || 'trace ' + tr.index}"`;
      if (kind === 'shape') { const i = +p.getAttribute('data-index'), sh = (fl.shapes || [])[i] || {};
        const at = sh.type === 'line' && sh.y0 === sh.y1 ? `, y = ${sh.y0}` : sh.type === 'line' && sh.x0 === sh.x1 ? `, x = ${sh.x0}` : '';
        name = `shape ${i} (${sh.name || sh.type || 'path'}${at})`; }
      if (kind === 'arrow') { const a = p.closest('.annotation'); owner = +a.getAttribute('data-index');
        const ann = fl.annotations[owner];
        name = `arrow of annotation ${owner}` + (ann && typeof ann.x === 'number' ? ` (x = ${+ann.x.toFixed(3)})` : ''); }
      if (kind === 'zero line' || kind === 'axis line') {
        const m = /\b([xy]\d*)(?:zl|lines-(?:above|below))\b/.exec(p.getAttribute('class') || '');
        const sp = p.closest('g.subplot');
        const sub = sp ? [...sp.classList].filter(c => c !== 'subplot').join(' ') : '';
        name = `${kind} (${m ? m[1] : '?'}${sub ? ', ' + sub : ''})`;
      }
      const clip = clipBox(p);
      const segs = [];
      const polys = [];
      for (const sp of subpaths(p)) {
        if (filled && sp.length > 2) polys.push(sp);
        for (let k = 0; k + 1 < sp.length; k++) {
          const s = clipSeg(sp[k], sp[k + 1], clip);
          if (s) segs.push(s);
        }
      }
      if (!segs.length) continue;
      T.push({name, kind, owner, hw: stroked ? sw / 2 : 0, faint: op <= FAINT, op, segs, polys,
              box: union(segs.map(s => boxOf(s)))});
    }
    return T;
  }

  const figures = [];
  const gds = [...document.querySelectorAll('.plotly-graph-div')];
  gds.forEach((gd, fi) => {
    const fl = gd._fullLayout;
    if (!fl) return;
    const container = gd.closest('div[id^="fig-"]') || gd.parentElement;
    const id = container.id || gd.id;
    const gr = gd.getBoundingClientRect();
    const figRect = {l: gr.left, r: gr.right, t: gr.top, b: gr.bottom};
    const cr = container.getBoundingClientRect();
    const blockRect = {l: cr.left, r: cr.right, t: cr.top, b: cr.bottom};
    const items = [];
    const tickAngles = {};
    for (const t of gd.querySelectorAll('text')) {
      if (t.closest('.hoverlayer, defs')) continue;
      const raw = (t.textContent || '').replace(/[​\s]+/g, ' ').trim();
      if (!raw) continue;
      if (getComputedStyle(t).visibility === 'hidden' || chainOpacity(t) < 0.01) continue;
      let kind = 'text', owner = null, label = raw;
      const ann = t.closest('.annotation');
      const tick = t.closest('g[class$="tick"]');
      const ttl = t.closest('g[class^="g-"][class$="title"]');
      if (ann) { kind = 'annotation'; owner = +ann.getAttribute('data-index');
        const a = fl.annotations && fl.annotations[owner]; if (a && a.text) label = a.text; }
      else if (t.closest('.legend')) kind = 'legend';
      else if (t.closest('.colorbar')) kind = 'colorbar';
      else if (tick && t.closest('[class*="axislayer"]')) {
        const ax = tick.getAttribute('class').replace(/tick$/, '');
        kind = 'tick label'; label = `${ax} tick ${raw}`;
        const m = /rotate\(([-\d.]+)/.exec(t.getAttribute('transform') || '');
        if (m && Math.abs(+m[1]) > 0.01) tickAngles[ax] = +m[1];
      } else if (ttl) {
        const g = ttl.getAttribute('class').split(' ')[0];
        if (g === 'g-gtitle') { kind = 'title'; if (fl.title && fl.title.text) label = fl.title.text; }
        else { kind = 'axis title'; const key = g.slice(2, -5).replace(/^([xy])(\d*)$/, (m0, a, n) => `${a}axis${n}`);
          const ax = fl[key]; if (ax && ax.title && ax.title.text) label = ax.title.text; }
      } else if (t.closest('.textpoint')) kind = 'trace text';
      const pieces = svgPieces(t);
      if (!pieces.length) continue;
      items.push({kind, label, owner, el: t, pieces, edge: figRect, html: false});
    }
    for (const el of container.querySelectorAll(opts.overlay)) {
      const cs = getComputedStyle(el);
      if (cs.visibility === 'hidden' || cs.display === 'none' || chainOpacity(el) < 0.01) continue;
      const r = el.getBoundingClientRect(); if (!r.width || !r.height) continue;
      const pieces = htmlPieces(el); if (!pieces.length) continue;
      const contour = el.classList.contains('simplex-contour-label');
      const txt = (el.textContent || '').replace(/\s+/g, ' ').trim();
      items.push({kind: contour ? 'contour label' : 'overlay label', label: txt || el.className, owner: null,
                  el, pieces, edge: blockRect, html: true, mathjax: !!el.querySelector('mjx-c'),
                  mjxFont: el.querySelector('mjx-c') ? getComputedStyle(el.querySelector('mjx-c')).fontFamily : null});
    }
    // the simplex's slider dots: HTML circles
    const targets = targetsOf(gd, fl);
    const pageBg = norm(getComputedStyle(document.body).backgroundColor);
    for (const d of container.querySelectorAll('.simplex-tick')) {
      const r = d.getBoundingClientRect(); if (!r.width) continue;
      const dcs = getComputedStyle(d), bw = parseFloat(dcs.borderTopWidth) || 0;
      const k = d.offsetWidth ? r.width / d.offsetWidth : 1;
      const cx = (r.left + r.right) / 2, cy = (r.top + r.bottom) / 2;
      const rad = r.width / 2 - (norm(dcs.borderTopColor) === pageBg ? bw * k : 0);
      const poly = Array.from({length: 33}, (_, k) => [cx + rad * Math.cos(k * Math.PI / 16), cy + rad * Math.sin(k * Math.PI / 16)]);
      const segs = poly.slice(1).map((p, k) => [poly[k], p]);
      targets.push({name: `slider dot (${[...d.classList].join(' ')})`, kind: 'marker', owner: null, hw: 0, faint: false,
                    op: 1, segs, polys: [poly], box: {l: r.left, r: r.right, t: r.top, b: r.bottom}});
    }

    // ---- clearances ----
    const pieceGap = (P, Q) => {
      let best = [Infinity, null];
      for (const p of P) for (const q of Q) {
        const ox = Math.min(p.r, q.r) - Math.max(p.l, q.l), oy = Math.min(p.b, q.b) - Math.max(p.t, q.t);
        const d = (ox > 0 && oy > 0) ? -Math.min(ox, oy) : Math.hypot(Math.max(0, -ox), Math.max(0, -oy));
        if (d < best[0]) best = [d, [(Math.max(p.l, q.l) + Math.min(p.r, q.r)) / 2, (Math.max(p.t, q.t) + Math.min(p.b, q.b)) / 2]];
      }
      return best;
    };
    const out = items.map((it, k) => {
      const ib = union(it.pieces);
      const hits = [];
      items.forEach((o, j) => { if (j === k) return;
        const ob = union(o.pieces);
        if (ob.l > ib.r + REACH || ob.r < ib.l - REACH || ob.t > ib.b + REACH || ob.b < ib.t - REACH) return;
        const [c, pt] = pieceGap(it.pieces, o.pieces);
        hits.push({what: `${o.label} (${o.kind})`, kind: 'label', c, pt, other: j}); });
      for (const T of targets) {
        if (it.kind === 'annotation' && T.kind === 'arrow' && T.owner === it.owner) continue;
        if (it.kind === 'contour label' && T.kind !== 'marker') continue;
        if (T.box.l > ib.r + REACH || T.box.r < ib.l - REACH || T.box.t > ib.b + REACH || T.box.b < ib.t - REACH) continue;
        let best = [Infinity, null];
        for (const p of it.pieces) {
          if (T.box.l > p.r + REACH || T.box.r < p.l - REACH || T.box.t > p.b + REACH || T.box.b < p.t - REACH) continue;
          for (const s of T.segs) {
            if (Math.min(s[0][0], s[1][0]) > p.r + REACH || Math.max(s[0][0], s[1][0]) < p.l - REACH
                || Math.min(s[0][1], s[1][1]) > p.b + REACH || Math.max(s[0][1], s[1][1]) < p.t - REACH) continue;
            const [d, q] = segRect(s[0], s[1], p);
            if (d - T.hw < best[0]) best = [d - T.hw, q];
          }
          for (const poly of T.polys) {           // a glyph inside a filled marker
            const cx = (p.l + p.r) / 2, cy = (p.t + p.b) / 2;
            if (inPoly(cx, cy, poly)) { const dep = -Math.min(p.r - p.l, p.b - p.t) / 2; if (dep < best[0]) best = [dep, [cx, cy]]; }
          }
        }
        if (best[0] === Infinity) continue;
        const byDesign = T.faint ? 'faint' : (it.html && T.kind !== 'marker' ? 'haloed' : null);
        hits.push({what: T.name, kind: T.kind, c: best[0], pt: best[1], byDesign});
      }
      let edge = Infinity, ept = null;
      for (const p of it.pieces) {
        const d = Math.min(p.l - it.edge.l, it.edge.r - p.r, p.t - it.edge.t, it.edge.b - p.b);
        if (d < edge) { edge = d; ept = [p.r > it.edge.r ? it.edge.r : p.l < it.edge.l ? it.edge.l : (p.l + p.r) / 2,
                                          p.b > it.edge.b ? it.edge.b : p.t < it.edge.t ? it.edge.t : (p.t + p.b) / 2]; }
      }
      hits.push({what: 'figure edge', kind: 'edge', c: edge, pt: ept});
      hits.sort((a, b) => a.c - b.c);
      it.el.setAttribute('data-la', `${fi}:${k}`);
      it.el.querySelectorAll('*').forEach(e => { if (!e.closest('mjx-assistive-mml')
        && [...e.childNodes].some(n => n.nodeType === 3 && n.data.trim())) e.setAttribute('data-la', `${fi}:${k}`); });
      const mjxFonts = {};                  // MathJax draws its glyphs from ::before content
      if (it.html) it.el.querySelectorAll('mjx-c').forEach(c => { const f = getComputedStyle(c).fontFamily;
        mjxFonts[f] = (mjxFonts[f] || 0) + 1; });
      const clean = hits.filter(h => !h.byDesign);
      return {kind: it.kind, label: it.label, html: it.html, mathjax: !!it.mathjax, mjxFonts,
              box: [ib.l, ib.r, ib.t, ib.b].map(r1),
              hits: hits.filter(h => h.c < TIGHT).map(h => ({what: h.what, kind: h.kind, c: r1(h.c),
                pt: h.pt ? h.pt.map(r1) : null, byDesign: h.byDesign || null, other: h.other === undefined ? null : h.other})),
              nearest: clean.slice(0, 3).map(h => [h.what, r1(h.c)])};
    });

    // ---- font evidence ----
    let unforced = 0;
    const walked = new WeakSet();
    const walk = (o, depth) => {
      if (!o || typeof o !== 'object' || depth > 12 || walked.has(o) || ArrayBuffer.isView(o)) return;
      if (typeof Node !== 'undefined' && o instanceof Node) return;
      walked.add(o);
      if (Array.isArray(o)) { if (o.length && typeof o[0] === 'object') o.forEach(x => walk(x, depth + 1)); return; }
      for (const k of Object.keys(o)) { if (k[0] === '_') continue;
        if (k === 'family' && typeof o[k] === 'string' && /(^|,)\s*["']?Baskerville["']?\s*(,|$)/i.test(o[k])) unforced++;
        else walk(o[k], depth + 1); }
    };
    walk(fl, 0); (gd._fullData || []).forEach(t => walk(t, 0));
    let sample = null;
    const simple = items.find(it => !it.html && it.el.querySelectorAll('tspan').length === 0
                                   && (it.kind === 'axis title' || it.kind === 'annotation'));
    if (simple) {
      const cs = getComputedStyle(simple.el), txt = simple.el.textContent;
      const w = fam => { cv.font = `${cs.fontStyle} ${cs.fontWeight} ${cs.fontSize} ${fam}`; return r1(cv.measureText(txt).width); };
      sample = {text: txt, size: cs.fontSize, family: cs.fontFamily, drawn: r1(simple.el.getComputedTextLength()),
                apple: w('Baskerville'), libre: w("'Libre Baskerville'"), georgia: w('Georgia')};
    }
    figures.push({index: fi, id, width: r1(gr.width), compact: gr.width < 576, items: out, tickAngles,
                  early: !!gd.__libreEarly, svgText: items.some(it => !it.html),
                  unforced, sample, family: fl.font && fl.font.family,
                  targets: targets.length, faintTargets: targets.filter(t => t.faint).length});
  });
  const faces = [...document.fonts].filter(f => /Libre Baskerville/.test(f.family))
    .map(f => ({style: f.style, weight: f.weight, status: f.status, range: (f.unicodeRange || '').slice(0, 24)}));
  return {dark: document.body.classList.contains('quarto-dark'), viewport: innerWidth,
          scrollWidth: document.documentElement.scrollWidth, libre: window.__libre || null, faces, figures};
}
"""

# Draws the outlines for a screenshot: the label's ink box in red, the other
# label (if any) in orange, the contact as a red ring.
MARK_JS = r"""
([boxes, points]) => {
  const add = (css) => { const d = document.createElement('div'); d.className = 'la-mark';
    d.style.cssText = 'position:absolute;pointer-events:none;z-index:2147483647;' + css; document.body.appendChild(d); };
  for (const [b, color] of boxes) add(`left:${b[0] + scrollX - 2}px;top:${b[2] + scrollY - 2}px;width:${b[1] - b[0] + 4}px;` +
    `height:${b[3] - b[2] + 4}px;outline:1.5px solid ${color};`);
  for (const p of points) add(`left:${p[0] + scrollX - 6}px;top:${p[1] + scrollY - 6}px;width:12px;height:12px;` +
    'border:2px solid #e11;border-radius:50%;box-sizing:border-box;');
}
"""


# --------------------------------------------------------------------------- #
#  Loading and measuring
# --------------------------------------------------------------------------- #
def new_context(browser, mode: str, font: str):
    ctx = browser.new_context(viewport={"width": 1280, "height": VIEWPORT_HEIGHT},
                              device_scale_factor=1, color_scheme="light")
    ctx.add_init_script(DARK_INIT_JS if mode == "dark" else LIGHT_INIT_JS)
    if font == "libre":
        ctx.add_init_script(FORCE_LIBRE_JS)
    return ctx


def platform_fonts(page) -> dict[str, dict[str, int]]:
    """Glyphs per font family, per tagged label ("<figure>:<label>"), as
    Chromium recorded drawing them (DevTools ``CSS.getPlatformFontsForNode``)."""
    cdp = page.context.new_cdp_session(page)
    try:
        cdp.send("DOM.enable")
        cdp.send("CSS.enable")
        root = cdp.send("DOM.getDocument", {"depth": 0})["root"]["nodeId"]
        ids = cdp.send("DOM.querySelectorAll", {"nodeId": root, "selector": "[data-la]"})["nodeIds"]
        out: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
        for nid in ids:
            attrs = cdp.send("DOM.getAttributes", {"nodeId": nid})["attributes"]
            tag = dict(zip(attrs[::2], attrs[1::2])).get("data-la")
            for f in cdp.send("CSS.getPlatformFontsForNode", {"nodeId": nid})["fonts"]:
                out[tag][f["familyName"]] += f["glyphCount"]
        return {k: dict(v) for k, v in out.items()}
    finally:
        cdp.detach()


def audit_load(ctx, base_url: str, path: str, width: int, opts: dict, fonts: bool = True):
    """Load one page at one width in a context (its mode and font are the
    context's), measure every figure; returns (result, page). The caller
    closes the page."""
    page = ctx.new_page()
    page.set_viewport_size({"width": width, "height": VIEWPORT_HEIGHT})
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(f"pageerror: {str(e)[:300]}"))
    page.goto(base_url + path, wait_until="load", timeout=60000)
    page.mouse.move(0, 0)
    settled = page.evaluate(SETTLE_JS)
    res = page.evaluate(AUDIT_JS, opts)
    res["settled"] = settled
    res["errors"] = errors
    if fonts:
        pf = platform_fonts(page)
        for fig in res["figures"]:
            tally: dict[str, int] = defaultdict(int)
            for k, item in enumerate(fig["items"]):
                item["fonts"] = {**pf.get(f"{fig['index']}:{k}", {}),
                                 **{f"MathJax: {fam}": n for fam, n in item.pop("mjxFonts", {}).items()}}
                for fam, n in item["fonts"].items():
                    tally[fam] += n
            fig["fonts"] = dict(tally)
    return res, page


def _opts() -> dict:
    return {"tight": TIGHT_PX, "faint": FAINT_ALPHA, "overlay": OVERLAY_LABELS}


def _worker(base_url: str, tasks, results) -> None:
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch()
        contexts: dict = {}
        try:
            while True:
                task = tasks.get()
                if task is None:
                    break
                name, path, width, mode, font = task
                key = (path, mode, font)
                if key not in contexts:
                    contexts[key] = new_context(browser, mode, font)
                t0 = time.time()
                try:
                    res, page = audit_load(contexts[key], base_url, path, width, _opts())
                    page.close()
                except Exception as e:  # noqa: BLE001 - a failed load is reported, not fatal
                    res = {"failed": f"{type(e).__name__}: {str(e)[:400]}", "figures": []}
                    # a context left in a bad state is replaced
                    try:
                        contexts.pop(key).close()
                    except Exception:  # noqa: BLE001
                        pass
                res.update(page=name, width=width, mode=mode, font=font, seconds=round(time.time() - t0, 1))
                results.put(res)
        finally:
            for c in contexts.values():
                try:
                    c.close()
                except Exception:  # noqa: BLE001
                    pass
            browser.close()


def run_loads(base_url: str, tasks: list[tuple], jobs: int, log) -> list[dict]:
    ctx = mp.get_context("spawn")
    tq, rq = ctx.Queue(), ctx.Queue()
    for t in tasks:
        tq.put(t)
    procs = [ctx.Process(target=_worker, args=(base_url, tq, rq), daemon=True) for _ in range(jobs)]
    for _ in procs:
        tq.put(None)
    for pr in procs:
        pr.start()
    out = []
    t0 = time.time()
    while len(out) < len(tasks):
        try:
            out.append(rq.get(timeout=300))
        except Exception:  # noqa: BLE001
            if not any(pr.is_alive() for pr in procs):
                log(f"workers exited with {len(tasks) - len(out)} load(s) unreported")
                break
            continue
        r = out[-1]
        if r.get("failed"):
            log(f"  load failed: {r['page']} {r['width']} {r['mode']} {r['font']}: {r['failed']}")
        if len(out) % 25 == 0 or len(out) == len(tasks):
            log(f"  {len(out)}/{len(tasks)} loads, {time.time() - t0:.0f} s")
    for pr in procs:
        pr.join(timeout=30)
    return out


# --------------------------------------------------------------------------- #
#  Aggregating
# --------------------------------------------------------------------------- #
def classify(c: float, kind: str, item_kind: str) -> str | None:
    """A hit's class. A tick label's position is fixed by Plotly (a set standoff
    from its axis, whatever the font), so it is "tight" only against another
    label: its gap to the plot's lines and zero lines is by design."""
    if kind == "edge":
        return "leaves" if c < 0 else None
    if c < COLLIDE_PX:
        return "collision"
    if c < TIGHT_PX and (item_kind != "tick label" or kind == "label"):
        return "tight"
    return None


def aggregate(loads: list[dict]) -> dict:
    """problems[font][figure][(label, what, class)] -> {worst, at, widths{mode: set},
    and the label and hit to find again for a screenshot}. A pair of labels is
    one row, whichever of the two it was measured from."""
    problems: dict = defaultdict(lambda: defaultdict(dict))
    by_design: dict = defaultdict(lambda: defaultdict(lambda: defaultdict(int)))
    rotated: dict = defaultdict(lambda: defaultdict(lambda: defaultdict(set)))
    for ld in loads:
        if ld.get("failed"):
            continue
        f, w, m = ld["font"], ld["width"], ld["mode"]
        for fig in ld["figures"]:
            for ax, ang in fig["tickAngles"].items():
                rotated[f][fig["id"]][(ax, ang)].add((w, m))
            for item in fig["items"]:
                me = f"{item['label']} ({item['kind']})"
                for h in item["hits"]:
                    if h["byDesign"]:
                        if h["c"] < COLLIDE_PX:
                            by_design[f][fig["id"]][h["byDesign"]] += 1
                        continue
                    cls = classify(h["c"], h["kind"], item["kind"])
                    if not cls:
                        continue
                    a, b = me, h["what"]
                    if h["kind"] == "label" and b < a:
                        a, b = b, a
                    rec = problems[f][fig["id"]].setdefault(
                        (a, b, cls), {"worst": h["c"], "at": (w, m), "widths": defaultdict(set),
                                      "label": item["label"], "what": h["what"]})
                    rec["widths"][m].add(w)
                    if h["c"] < rec["worst"] or (h["c"] == rec["worst"] and w < rec["at"][0]):
                        rec.update(worst=h["c"], at=(w, m), label=item["label"], what=h["what"])
    return {"problems": problems, "by_design": by_design, "rotated": rotated}


def fmt_widths(widths: dict[str, set], step: int) -> str:
    light, dark = sorted(widths.get("light", ())), sorted(widths.get("dark", ()))
    if light == dark:
        return f"{bands(light, step)} (both modes)"
    parts = []
    if light:
        parts.append(f"light: {bands(light, step)}")
    if dark:
        parts.append(f"dark: {bands(dark, step)}")
    return "; ".join(parts)


def md_label(s: str) -> str:
    return s.replace("|", "\\|")


# --------------------------------------------------------------------------- #
#  Screenshots
# --------------------------------------------------------------------------- #
def shoot(browser, base_url: str, path: str, width: int, mode: str, font: str, fig_id: str,
          label: str, what: str, out: Path) -> dict | None:
    """Reload, find the label in the figure, outline it and its contact, and
    save the figure's crop. Returns the item's hit on ``what`` (or None)."""
    ctx = new_context(browser, mode, font)
    try:
        res, page = audit_load(ctx, base_url, path, width, _opts(), fonts=False)
        fig = next((f for f in res["figures"] if f["id"] == fig_id), None)
        if fig is None:
            page.close()
            return None
        item = next((i for i in fig["items"] if i["label"] == label), None)
        boxes, points, hit = [], [], None
        if item:
            boxes.append((item["box"], "#e11"))
            hit = next((h for h in item["hits"] if h["what"] == what), None)
            if hit and hit.get("pt"):
                points.append(hit["pt"])
                if hit.get("other") is not None:
                    boxes.append((fig["items"][hit["other"]]["box"], "#f80"))
        # Scroll (instantly: Bootstrap makes scrolling smooth) so the figure
        # starts near the top of the viewport, and crop it there. A full-page
        # screenshot would resize the viewport, and the simplex refits to it.
        page.evaluate(MARK_JS, [boxes, points])     # in page coordinates, before scrolling
        # hide the fixed navbar (its transition would hold the old visibility a while)
        page.evaluate("() => document.querySelectorAll('#quarto-header').forEach(h => {"
                      " h.style.setProperty('transition', 'none', 'important');"
                      " h.style.setProperty('visibility', 'hidden', 'important'); })")
        pad = 10
        rect = page.evaluate("""([i, pad]) => { const gd = document.querySelectorAll('.plotly-graph-div')[i];
          const c = gd.closest('div[id^="fig-"]') || gd; const s = c.querySelector('.simplex-scale');
          const v = s || gd;                  // the simplex's labels reach past its box: crop to the figure block
          window.scrollTo({top: scrollY + v.getBoundingClientRect().top - pad, behavior: 'instant'});
          const r = v.getBoundingClientRect(), h = (s ? c : gd).getBoundingClientRect();
          return [h.left, r.top, h.width, r.height]; }""", [fig["index"], pad])
        page.wait_for_timeout(100)
        clip = {"x": max(0, rect[0] - pad), "y": max(0, rect[1] - pad),
                "width": min(rect[2] + 2 * pad, width), "height": min(rect[3] + 2 * pad, VIEWPORT_HEIGHT)}
        page.screenshot(path=str(out), clip=clip)
        page.close()
        return hit
    finally:
        ctx.close()


def side_by_side(left: Path, right: Path, out: Path, titles: tuple[str, str]) -> None:
    from PIL import Image, ImageDraw, ImageFont
    a, b = Image.open(left).convert("RGB"), Image.open(right).convert("RGB")
    try:
        font = ImageFont.load_default(size=18)
    except TypeError:
        font = ImageFont.load_default()
    head = 34
    W, H = a.width + b.width + 30, max(a.height, b.height) + head
    sheet = Image.new("RGB", (W, H), (136, 136, 136))
    sheet.paste(a, (10, head)), sheet.paste(b, (a.width + 20, head))
    d = ImageDraw.Draw(sheet)
    d.text((12, 8), titles[0], fill=(0, 0, 0), font=font)
    d.text((a.width + 22, 8), titles[1], fill=(0, 0, 0), font=font)
    sheet.save(out)
    left.unlink(), right.unlink()


# --------------------------------------------------------------------------- #
#  Report
# --------------------------------------------------------------------------- #
def report(loads: list[dict], agg: dict, args, pages: list[tuple[str, str]], shots: dict, step: int,
           site_info: list[str]) -> str:
    L: list[str] = []
    ok = [ld for ld in loads if not ld.get("failed")]
    fonts = args.fonts
    L += ["# Figure labels in Libre Baskerville", "",
          f"Run {dt.datetime.now():%Y-%m-%d %H:%M}, by `tools/check_labels.py`. Site: `{args.site}`.", ""]
    L += site_info + [""]
    widths = sorted({ld["width"] for ld in ok})
    L += [f"{len(ok)} loads ({len(loads) - len(ok)} failed): pages {', '.join(n for n, _ in pages)}; "
          f"fonts {', '.join(fonts)}; modes {', '.join(sorted({ld['mode'] for ld in ok}))}; "
          f"widths {bands(widths, step)} px.", ""]
    L += ["Clearance is measured from each label's ink (see the tool's docstring), in CSS px; a "
          f"**collision** is under {COLLIDE_PX} px (the ink touches or overlaps; a negative number "
          f"is the depth of the overlap), **tight** is under {TIGHT_PX} px, and **leaves** is ink "
          "past the figure's edge. Widths are viewport widths.", ""]

    # ---- did Libre render ----
    L += ["## Which font drew the figures", ""]
    for font in fonts:
        fl = [ld for ld in ok if ld["font"] == font]
        tally: dict[str, int] = defaultdict(int)
        for ld in fl:
            for fig in ld["figures"]:
                for fam, n in fig.get("fonts", {}).items():
                    tally[fam] += n
        total = sum(tally.values()) or 1
        fams = ", ".join(f"{fam} {100 * n / total:.2f}% ({n} glyphs)" for fam, n in
                         sorted(tally.items(), key=lambda kv: -kv[1]))
        L += [f"**{FONT_NAMES[font]}** (`{font}`), every load: glyphs drawn, by font: {fams}. (Chromium's "
              "record, `CSS.getPlatformFontsForNode`; MathJax draws its glyphs from CSS `content`, which that "
              "record leaves out, so those are counted by their computed font.)", ""]
        if font == "libre":
            unforced = sum(fig["unforced"] for ld in fl for fig in ld["figures"])
            faces = fl[0]["faces"] if fl else []
            loaded = sorted({f"{f['style']} {f['weight']}" for ld in fl for f in ld["faces"] if f["status"] == "loaded"})
            bad = [f"{ld['page']} {ld['width']} {ld['mode']}" for ld in fl
                   if not ld.get("libre") or not ld["libre"].get("wrapped")
                   or not all(x["faces"] for x in (ld["libre"].get("loads") or [{"faces": 0}])
                              if x["spec"] in ("400 16px", "italic 400 16px"))]
            L += [f"- Libre Baskerville faces the page declares (from its Google Fonts stylesheet): {len(faces)}; "
                  f"loaded: {', '.join(loaded) or 'none'}.",
                  f"- Font families still naming Baskerville in any figure's full layout or data: {unforced}.",
                  f"- Loads where plotly.js was not wrapped or the regular and italic faces did not load: "
                  f"{len(bad)}{' (' + ', '.join(bad[:5]) + ')' if bad else ''}.", ""]
        # glyphs not in the main font, by character class
        others: dict[str, set] = defaultdict(set)
        for ld in fl:
            for fig in ld["figures"]:
                for item in fig["items"]:
                    fams = item.get("fonts", {})
                    fams = {k: v for k, v in fams.items() if not k.startswith("MathJax")}
                    if len(fams) > 1:
                        main = max(fams, key=fams.get)
                        for fam in fams:
                            if fam != main:
                                others[fam].add(f"{fig['id']}: {item['label']}")
        for fam, labs in sorted(others.items()):
            ex = sorted(labs)
            L += [f"- In {fam} (a glyph the label's main font lacks): {len(ex)} label(s), e.g. "
                  + "; ".join(md_label(x) for x in ex[:6]) + ".", ""]
    samples: dict = {}
    for ld in ok:
        for fig in ld["figures"]:
            if fig.get("sample") and ld["width"] >= 820:
                samples.setdefault(fig["id"], {}).setdefault(ld["font"], fig["sample"])
    if samples:
        L += ["One plain label per figure, at 820 px or wider: its drawn width in each font, and, from the "
              "Libre load, the canvas width of the same text in each font at the same size (the drawn "
              "width matching Libre Baskerville's is the measured-width check).", "",
              "| figure | text | size | drawn, page font | drawn, Libre | canvas: Baskerville | "
              "canvas: Libre Baskerville | canvas: Georgia | Libre / page |", "|:--|:--|--:|--:|--:|--:|--:|--:|--:|"]
        for fid, d in samples.items():
            pg, lb = d.get("page"), d.get("libre")
            ref = lb or pg
            ratio = f"{lb['drawn'] / pg['drawn']:.2f}" if pg and lb and pg["drawn"] else ""
            L.append(f"| {fid} | {md_label(ref['text'][:40])} | {ref['size']} | {pg['drawn'] if pg else ''} | "
                     f"{lb['drawn'] if lb else ''} | {lb['apple'] if lb else ''} | {lb['libre'] if lb else ''} | "
                     f"{lb['georgia'] if lb else ''} | {ratio} |")
        L.append("")

    # light and dark: the same label geometry?
    geo = {(ld["font"], ld["mode"], ld["width"], f["id"]): [(i["label"], i["box"]) for i in f["items"]]
           for ld in ok for f in ld["figures"]}
    pairs = [(k, geo.get((k[0], "dark", k[2], k[3]))) for k in geo if k[1] == "light"]
    pairs = [(k, d) for k, d in pairs if d is not None]
    if pairs:
        n_diff = sum(geo[k] != d for k, d in pairs)
        L += [f"Light and dark mode: {len(pairs)} (font, width, figure) pairs loaded in both; the label ink "
              f"boxes differ in {n_diff}.", ""]
    # viewport width -> plot width (the column narrows where the sidebar appears)
    pw: dict = defaultdict(dict)
    for ld in ok:
        if ld["mode"] == "light" and ld["font"] == fonts[0]:
            for f in ld["figures"]:
                pw[f["id"]][ld["width"]] = f["width"]
    marks = [w for w in (360, 390, 570, 620, 630, 760, 770, 890, 900, 1190, 1280, 1440)
             if any(w in d for d in pw.values())]
    if pw:
        L += ["Plot width (px) at some viewport widths: Plotly's compact layout is below 576.", "",
              "| figure | " + " | ".join(str(w) for w in marks) + " |", "|:--|" + "--:|" * len(marks)]
        for fid, d in pw.items():
            L.append(f"| {fid} | " + " | ".join(f"{d[w]:g}" if w in d else "" for w in marks) + " |")
        L.append("")

    # ---- summary ----
    figs = sorted({fig["id"] for ld in ok for fig in ld["figures"]},
                  key=lambda i: next((k, j) for k, (n, _) in enumerate(pages) for ld in ok if ld["page"] == n
                                     for j, f in enumerate(ld["figures"]) if f["id"] == i))
    page_of = {fig["id"]: ld["page"] for ld in ok for fig in ld["figures"]}
    L += ["## Summary", "",
          "| figure | " + " | ".join(f"{FONT_NAMES[f]}: collisions · leaves · tight" for f in fonts) + " |",
          "|:--|" + "--:|" * len(fonts)]
    for fid in figs:
        cells = []
        for font in fonts:
            pr = agg["problems"][font].get(fid, {})
            n = defaultdict(int)
            worst = {}
            for (lab, what, cls), rec in pr.items():
                n[cls] += 1
                worst[cls] = min(worst.get(cls, 99), rec["worst"])
            cells.append(" · ".join(
                f"{n[c]}" + (f" (worst {worst[c]:+.1f})" if n[c] else "") for c in ("collision", "leaves", "tight")))
        L.append(f"| {page_of[fid]} / {fid} | " + " | ".join(cells) + " |")
    L += ["", "Counts are distinct (label, what it meets) pairs over every width and mode.", ""]

    # ---- problems ----
    for font in fonts:
        L += [f"## {FONT_NAMES[font][0].upper() + FONT_NAMES[font][1:]}: problems by figure", ""]
        any_ = False
        for fid in figs:
            pr = agg["problems"][font].get(fid, {})
            if not pr:
                continue
            any_ = True
            L += [f"### {page_of[fid]} / {fid}", "",
                  "| | label | meets | worst (px) | at | widths |", "|:--|:--|:--|--:|:--|:--|"]
            order = {"collision": 0, "leaves": 1, "tight": 2}
            for (lab, what, cls), rec in sorted(pr.items(), key=lambda kv: (order[kv[0][2]], kv[1]["worst"])):
                L.append(f"| {cls} | {md_label(lab)} | {md_label(what)} | {rec['worst']:+.1f} | "
                         f"{rec['at'][0]} {rec['at'][1]} | {fmt_widths(rec['widths'], step)} |")
            L.append("")
            if (font, fid) in shots:
                L += [f"![worst case]({shots[(font, fid)]})", ""]
        if not any_:
            L += ["None.", ""]

    # ---- rotated ticks, by design ----
    L += ["## Tick labels Plotly rotated", ""]
    rows = []
    for font in fonts:
        for fid, axes in agg["rotated"][font].items():
            for (ax, ang), wm in axes.items():
                ws = defaultdict(set)
                for w, m in wm:
                    ws[m].add(w)
                rows.append(f"| {FONT_NAMES[font]} | {fid} | {ax} | {ang:g}° | {fmt_widths(ws, step)} |")
    L += (["| font | figure | axis | angle | widths |", "|:--|:--|:--|--:|:--|"] + sorted(rows)
          if rows else ["None, in either font."]) + [""]
    L += ["## Contacts by design (not counted above)", ""]
    rows = []
    for font in fonts:
        for fid, d in agg["by_design"][font].items():
            for why, n in d.items():
                rows.append(f"| {FONT_NAMES[font]} | {fid} | {why} | {n} |")
    L += (["Label ink touching a faint line (opacity ≤ "
           f"{FAINT_ALPHA}), or an overlay label with a halo touching a line, summed over every load:", "",
           "| font | figure | kind | contacts |", "|:--|:--|:--|--:|"] + sorted(rows)
          if rows else ["None."]) + [""]
    fails = [ld for ld in loads if ld.get("failed")]
    if fails:
        L += ["## Failed loads", ""] + [f"- {ld['page']} {ld['width']} {ld['mode']} {ld['font']}: {ld['failed']}"
                                         for ld in fails] + [""]
    errs = sorted({e for ld in ok for e in ld.get("errors", [])})
    if errs:
        L += ["## Page errors", ""] + [f"- {e}" for e in errs[:20]] + [""]
    return "\n".join(L)


# --------------------------------------------------------------------------- #
#  Main
# --------------------------------------------------------------------------- #
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--site", default=str(REPO_ROOT / "_site"))
    ap.add_argument("--pages", nargs="*", help="slugs or .html paths (default: every non-draft post)")
    ap.add_argument("--fonts", nargs="*", default=list(FONTS), choices=FONTS)
    ap.add_argument("--modes", nargs="*", default=list(MODES), choices=MODES)
    ap.add_argument("--widths", nargs="*", type=int, default=list(WIDTHS))
    ap.add_argument("--sweep", action="store_true", help="add every --sweep-widths step")
    ap.add_argument("--sweep-widths", nargs=3, type=int, default=list(SWEEP), metavar=("FROM", "TO", "STEP"))
    ap.add_argument("--jobs", type=int, default=max(1, min(4, (os.cpu_count() or 2) // 2)))
    ap.add_argument("--out", default=str(REPO_ROOT / "_layout" / "libre"))
    ap.add_argument("--no-shots", action="store_true")
    ap.add_argument("--strict", action="store_true", help="collisions in Libre Baskerville also fail the run")
    ap.add_argument("--from-json", metavar="PATH", help="skip the loads: report (and shoot) an earlier labels.json")
    args = ap.parse_args(argv)

    site = Path(args.site).resolve()
    out = Path(args.out).resolve()
    (out / "shots").mkdir(parents=True, exist_ok=True)
    pages = [page_path(s) for s in (args.pages or default_pages(REPO_ROOT))]
    widths = set(args.widths)
    a, b, step = args.sweep_widths
    if args.sweep:
        widths |= set(range(a, b + 1, step))
    widths = sorted(widths, reverse=True)
    tasks = [(n, p, w, m, f) for (n, p) in pages for f in args.fonts for m in args.modes for w in widths]

    def log(msg: str) -> None:
        print(msg, flush=True)

    site_info = []
    for n, p in pages:
        html = site / p
        if html.is_file():
            built = dt.datetime.fromtimestamp(html.stat().st_mtime)
            src = REPO_ROOT / Path(p).with_suffix(".qmd")
            newer = [q.name for q in src.parent.glob("*") if q.suffix in (".qmd", ".py")
                     and q.stat().st_mtime > html.stat().st_mtime] if src.is_file() else []
            site_info.append(f"- `{p}` built {built:%Y-%m-%d %H:%M}"
                             + (f"; NEWER SOURCES: {', '.join(newer)}" if newer else "; no source in its folder is newer."))
    if not args.from_json:
        log(f"{len(tasks)} loads with {args.jobs} worker(s): {len(pages)} page(s), fonts {args.fonts}, "
            f"modes {args.modes}, {len(widths)} widths")
    with SiteServer(site) as srv:
        if args.from_json:
            loads = json.loads(Path(args.from_json).read_text())
            args.fonts = [f for f in FONTS if any(ld.get("font") == f for ld in loads)]
        else:
            loads = run_loads(srv.url, tasks, args.jobs, log)
            (out / "labels.json").write_text(json.dumps(loads, indent=1, ensure_ascii=False))
        agg = aggregate(loads)
        shots: dict = {}
        if not args.no_shots:
            from playwright.sync_api import sync_playwright
            with sync_playwright() as p:
                browser = p.chromium.launch()
                for font in args.fonts:
                    other = next((f for f in args.fonts if f != font), None)
                    for fid, pr in agg["problems"][font].items():
                        real = {k: v for k, v in pr.items() if k[2] in ("collision", "leaves")}
                        if not real:
                            continue
                        _, rec = min(real.items(), key=lambda kv: (kv[1]["worst"], kv[1]["at"][0]))
                        lab, what = rec["label"], rec["what"]
                        w, m = rec["at"]
                        name, path = next((n, pp) for n, pp in pages
                                          if any(ld["page"] == n and any(f["id"] == fid for f in ld["figures"])
                                                 for ld in loads if not ld.get("failed")))
                        stem = f"{name}_{fid}_{font}_{w}_{m}"
                        one = out / "shots" / f"{stem}_a.png"
                        shoot(browser, srv.url, path, w, m, font, fid, lab, what, one)
                        if other:
                            two = out / "shots" / f"{stem}_b.png"
                            shoot(browser, srv.url, path, w, m, other, fid, lab, what, two)
                            side_by_side(one, two, out / "shots" / f"{stem}.png",
                                         (f"{FONT_NAMES[font]}, {w} px, {m}", f"{FONT_NAMES[other]}, same"))
                        else:
                            one.rename(out / "shots" / f"{stem}.png")
                        shots[(font, fid)] = f"shots/{stem}.png"
                browser.close()
    md = report(loads, agg, args, pages, shots, step, site_info)
    (out / "report.md").write_text(md)
    log(f"report: {out / 'report.md'}")

    status = 0
    for ld in loads:
        if ld.get("failed"):
            status = 1
        if ld.get("font") == "libre" and not ld.get("failed"):
            lib = ld.get("libre") or {}
            if not lib.get("wrapped") or any(f["unforced"] or (f["early"] and f["svgText"]) for f in ld["figures"]):
                status = 1
            tally = defaultdict(int)
            for fig in ld["figures"]:
                for fam, n in fig.get("fonts", {}).items():
                    tally[fam] += n
            if tally and max(tally, key=tally.get) != "Libre Baskerville":
                status = 1
    for font in args.fonts:
        if font == "page" or args.strict:
            for pr in agg["problems"][font].values():
                if any(k[2] in ("collision", "leaves") for k in pr):
                    status = 1
    log("fails" if status else "ok")
    return status


if __name__ == "__main__":
    sys.exit(main())
