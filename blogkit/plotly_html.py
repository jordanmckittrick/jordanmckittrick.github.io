"""Plotly figures as HTML we write ourselves, for Quarto pages.

Left to itself, a Plotly figure reaches a Quarto page through Plotly's notebook
renderer, which brings its own baggage with every figure: a ``<script>`` tag
for plotly.js and another for MathJax 2. A post with five figures loads each of
them five times, and MathJax 2 takes over ``window.MathJax``, so the page's
equations end up typeset by MathJax 2 instead of the site's MathJax 3.

This module writes the figure's HTML itself:

* plotly.js is loaded once per page, however many figures there are: every
  figure waits on one shared promise (``window.blogkitPlotly``), and the first
  figure on the page to run inserts the one ``<script>`` tag (the same CDN
  build and SRI hash Plotly's own ``include_plotlyjs="cdn"`` uses);
* MathJax is never loaded: the page's own MathJax 3 typesets the page;
* the figure's ``fig-alt`` is passed through as ``role="img"`` plus an
  ``aria-label`` on the figure's outer ``<div>``, since Quarto puts ``fig-alt``
  only on images;
* a figure with a fixed ``layout.width`` is drawn at that width (its design
  width) or the text column's, whichever is narrower: the div gets
  ``width: <design width>px; max-width: 100%``, and ``layout.width`` is left
  out so that plotly.js sizes the plot to the div, and re-sizes it when the
  window changes (``config.responsive``). Its height stays fixed. With
  ``styles.css``'s grid rule for code-cell figures, the caption wraps at the
  plot's edge at every width;
* such a figure also has a compact layout, for when its plot is narrower than
  :data:`COMPACT_BELOW_PX` (a phone, or a tablet with a table of contents
  beside the text): see "The compact layout" below;
* on a touch screen every figure, at every width, has no drag-to-zoom and no
  mode bar, so a swipe that starts on it scrolls the page: see "The touch
  interaction" below.

Otherwise the figure is serialized exactly as :func:`plotly.io.to_html` does it
(``to_json_plotly`` on the figure dict; a div sized from ``layout.width`` and
``layout.height``; ``config`` defaulting ``responsive`` to true), so at its
design width it renders the same as it did through the notebook renderer.

Usage, in a figure builder::

    from blogkit.plotly_html import page_figure
    return page_figure(fig, alt=alt)

The result is still the ``go.Figure`` (its class is swapped in place, nothing is
copied); only how a notebook displays it changes. In a post, read the cell's
``fig-alt`` back with :func:`fig_alt`.

The compact layout
------------------
A figure laid out for an 841 px column does not survive being squeezed into a
339 px one: labels run off the edge or into each other, and Plotly's drag-to-
zoom catches the swipe a phone reader meant as a scroll. So a figure drawn at
the column's width (``fit_column``) has two layouts: its own, the desktop
layout, and a compact override that applies while its plot is narrower than
:data:`COMPACT_BELOW_PX`. At that width or wider the figure is exactly as
built.

The override is a dict of plotly.js attribute strings (as
``Plotly.relayout`` takes them) to values; edits to items of a layout array
(``annotations[2]``, ``annotations[3].text``) are sent as one value for the
whole array, since ``Plotly.relayout`` mis-indexes a mix of the two::

    page_figure(fig, alt=alt, compact={
        "layout": {"height": 480, "margin.r": 16, "annotations[2].ax": -40},
        "traces": {7: {"visible": False}},
    })

``layout`` entries are applied with ``Plotly.relayout``; ``traces`` maps a
trace's index in ``fig.data`` to style attributes applied with
``Plotly.restyle`` (both in one ``Plotly.update``). Use ``traces`` for
attributes such as ``visible`` or ``textposition``, never for a trace's data:
the data are the same in both layouts. A figure in its compact layout also
takes the touch interaction (below), whatever the input.

Leaving the compact layout puts back the desktop value of every attribute
the override set (one it had not set is reset to plotly.js's default), so the
figure returns exactly to its desktop layout. A small script shared by every
figure on the page does the switching: before the first draw it picks the
layout for the plot's width, so a phone never draws the desktop layout
first; afterwards a ``ResizeObserver`` switches whenever the plot's width
crosses the threshold. A ``height`` in the override also resizes the plot's
div, so the page reserves the right space before plotly.js has loaded.

The switch also asks plotly.js to size the plot to its div (``autosize``),
as its own window-resize handler does. Without that, the switch runs before
the handler has noticed the new width, so the plot is drawn at its old width,
and the axis ranges plotly.js widens to fit annotations at that width stay
widened when the handler redraws it at the new one.

The touch interaction
---------------------
Plotly's drag-to-zoom takes a drag that starts on the plot as a zoom (or a
selection box), so on a touch screen a reader who swipes across a figure to
scroll gets a zoom instead. The interaction is therefore chosen by the input,
not the width: where the primary input is a touch screen
(:data:`TOUCH_QUERY`: it cannot hover and its pointer is coarse), every
figure, at every width, has no drag-to-zoom (``dragmode: false`` and every
axis ``fixedrange``, which also rules out scroll zoom) and no mode bar, so a
swipe that starts on it scrolls the page. Hover is left as it is: a tap
shows the readout. A figure in its compact layout gets the same interaction
with a mouse too, so on a narrow window nothing on the figure catches a
drag. Otherwise (a mouse or trackpad as the primary input, and the desktop
layout) the figure keeps Plotly's own interaction.

On a touch screen the figure also takes the page's cursor, from a rule in the
site's ``styles.css`` rather than from here, so that it reaches every Plotly
figure on the site, including any blogkit does not write. On a device that
cannot hover, plotly.js sets the page root's cursor to the plot's for the
length of every touch; cursor is inherited, so each change restyles the
whole page, and with the two the same it changes nothing.

The layout still follows the plot's width alone. Like the compact layout,
the interaction is merged into the figure before its first draw, and is
switched (and put back to the desktop values) when the input changes, or
when the compact layout comes or goes.

Dark mode
---------
The site's dark mode is Quarto's: the navbar toggle (or a saved choice) puts
``quarto-dark`` on ``<body>``. In dark mode a figure is drawn in its dark
colours, which change nothing but colours (see ``blogkit.brand_plotly``):

* the "blog_dark" template is layered on the figure's own template: the page
  colours, text, axes, and the plotly_white defaults (arrows, hover border,
  spike line, mode bar);
* every colour the figure sets to a scaffolding role's light value (a shape,
  a trace, an annotation's box) takes the role's dark value. The roles are
  ``brand_plotly.ROLES`` and any the figure passes as ``roles``; only
  attributes whose names end in ``color`` are matched;
* ``dark`` holds anything else, as attribute edits in the compact override's
  format: ``{"layout": {...}, "traces": {index: {...}}}``.

Dark mode is one more state of the same switch: the script works out the
layout for each state (desktop, compact or not, dark or not, touch or not)
from the desktop layout, with the compact override applied before the dark
colours, so a compact figure in dark mode has both, and sends plotly.js only
what differs between the old state and the new. The first draw already uses
the page's mode, so a dark page never shows a light figure first; afterwards
a ``MutationObserver`` on ``<body>``'s class switches the figure when the
reader presses the toggle.
"""

from __future__ import annotations

import base64
import copy
import hashlib
import html
import json
import re
from functools import lru_cache
from pathlib import Path

import plotly.graph_objects as go
import plotly.io as pio
from plotly.io.json import to_json_plotly
from plotly.offline import get_plotlyjs, get_plotlyjs_version

from blogkit.brand_plotly import ROLES, Role


# --------------------------------------------------------------------------- #
#  plotly.js, once per page
# --------------------------------------------------------------------------- #
def plotly_js_url() -> str:
    """The CDN build matching the plotly.js bundled with the Python package."""
    return f"https://cdn.plot.ly/plotly-{get_plotlyjs_version()}.min.js"


@lru_cache(maxsize=None)
def plotly_js_integrity() -> str:
    """SRI hash of that build (the bundled copy is byte-identical to the CDN's)."""
    digest = hashlib.sha256(get_plotlyjs().encode("utf-8")).digest()
    return "sha256-" + base64.b64encode(digest).decode("ascii")


def _loader_js() -> str:
    """A promise for ``window.Plotly``, shared by every figure on the page.

    The first figure to run creates it and inserts the one ``<script>`` tag;
    the rest find it already there. If plotly.js is already on the page (a
    figure written another way loaded it first), that copy is used.
    ``PlotlyConfig.MathJaxConfig = 'local'`` keeps plotly.js from reconfiguring
    the page's MathJax, as Plotly's own HTML does.
    """
    return (
        "window.blogkitPlotly = window.blogkitPlotly || new Promise(function (resolve, reject) {\n"
        "  if (window.Plotly) { resolve(window.Plotly); return; }\n"
        "  window.PlotlyConfig = window.PlotlyConfig || {MathJaxConfig: 'local'};\n"
        "  var s = document.createElement('script');\n"
        f"  s.src = {json.dumps(plotly_js_url())};\n"
        f"  s.integrity = {json.dumps(plotly_js_integrity())};\n"
        "  s.crossOrigin = 'anonymous';\n"
        "  s.charset = 'utf-8';\n"
        "  s.onload = function () { resolve(window.Plotly); };\n"
        "  s.onerror = function () { reject(new Error('plotly.js failed to load: ' + s.src)); };\n"
        "  document.head.appendChild(s);\n"
        "});\n"
    )


# --------------------------------------------------------------------------- #
#  The compact layout and the touch interaction
# --------------------------------------------------------------------------- #
#: A figure whose plot is narrower than this (px) takes its compact layout.
#: Bootstrap's "sm" breakpoint: below it is a phone.
COMPACT_BELOW_PX = 576

#: Where this media query matches, the primary input is a touch screen (it
#: cannot hover, and its pointer is coarse), and every figure takes the touch
#: interaction (see the module docstring).
TOUCH_QUERY = "(hover: none) and (pointer: coarse)"

_PATH_TOKEN = re.compile(r"([^.\[\]]+)|\[(\d+)\]")
# An edit to one item of a layout array: "annotations[3]" or "shapes[0].x0".
_ARRAY_ITEM = re.compile(r"(annotations|shapes|images)\[(\d+)\](?:\.(.+))?")


def _get_path(obj, path: str):
    """The value at a plotly.js attribute string (``"annotations[2].font.size"``),
    or None where the figure does not set it."""
    for key, index in _PATH_TOKEN.findall(path):
        try:
            obj = obj[int(index)] if index else obj[key]
        except (KeyError, IndexError, TypeError):
            return None
    return obj


def _set_path(obj, path: str, value) -> None:
    """Set the value at a plotly.js attribute string, making dicts on the way."""
    keys = [int(i) if i else k for k, i in _PATH_TOKEN.findall(path)]
    for k in keys[:-1]:
        if isinstance(obj, dict):
            obj = obj.setdefault(k, {})
        else:
            obj = obj[k]
    obj[keys[-1]] = value


def _whole_arrays(layout: dict, edits: dict) -> dict:
    """``edits`` with every edit to an item of a layout array (``annotations[2]``,
    ``annotations[3].text``, ...) folded into one value for the whole array.

    Plotly.relayout mis-indexes when one call both replaces an item of an
    array and edits a property of another (the edited annotation ends up on
    the wrong item), so each array the override touches is sent whole: the
    desktop array with the edits applied, in order.
    """
    out, arrays = {}, {}
    for k, v in edits.items():
        m = _ARRAY_ITEM.fullmatch(k)
        if not m:
            out[k] = v
            continue
        name, i, sub = m.group(1), int(m.group(2)), m.group(3)
        items = arrays.setdefault(name, copy.deepcopy(layout.get(name, [])))
        if sub is None:
            if i == len(items):
                items.append(v)
            else:
                items[i] = v
        else:
            _set_path(items[i], sub, v)
    out.update(arrays)
    return out


def _touch_spec(layout: dict) -> dict:
    """The touch interaction, and the desktop values it replaces.

    ``on`` turns off drag-to-zoom: ``dragmode: false`` and every axis
    ``fixedrange``; ``off`` holds the desktop value of each (None, which
    plotly.js reads as "reset to default", where the desktop layout leaves it
    unset). The mode bar is hidden by the div's class, not the layout.
    """
    axes = {k for k in layout if re.fullmatch(r"[xy]axis\d*", k)} | {"xaxis", "yaxis"}
    on = {"dragmode": False}
    on.update({f"{ax}.fixedrange": True for ax in sorted(axes)})
    return {"query": TOUCH_QUERY, "on": on, "off": {k: _get_path(layout, k) for k in on}}


def _compact_spec(fig_dict: dict, compact: dict | None) -> dict:
    """The compact override and the desktop values it replaces, for the script.

    ``on`` is the figure's own ``compact["layout"]`` and ``compact["traces"]``;
    ``off`` holds the desktop value of each attribute ``on`` sets (None where
    the desktop layout leaves it unset). Trace attributes are laid out as
    ``Plotly.update`` takes them: one list per attribute, aligned with
    ``indices``. (The interaction a compact figure takes is the touch spec's.)
    """
    compact = compact or {}
    layout = fig_dict.get("layout", {})
    data = fig_dict.get("data", [])

    on_layout = _whole_arrays(layout, compact.get("layout", {}))
    if "height" in on_layout:
        # Given a height, Plotly.relayout also writes the plot's current width
        # into the layout, which stops plotly.js sizing the plot to its div: a
        # figure switched at 537 px would stay 537 px wide at any width after.
        # An explicit width: null in the same call prevents that (both ways).
        on_layout["width"] = None
    off_layout = {k: _get_path(layout, k) for k in on_layout}

    traces = {int(i): attrs for i, attrs in compact.get("traces", {}).items()}
    indices = sorted(traces)
    on_traces, off_traces = {}, {}
    for attr in sorted({a for attrs in traces.values() for a in attrs}):
        off_traces[attr] = [_get_path(data[i], attr) for i in indices]
        on_traces[attr] = [traces[i].get(attr, off) for i, off in zip(indices, off_traces[attr])]

    return {
        "below": COMPACT_BELOW_PX,
        "indices": indices,
        "on": {"layout": on_layout, "traces": on_traces,
               "height": on_layout.get("height", layout.get("height"))},
        "off": {"layout": off_layout, "traces": off_traces, "height": layout.get("height")},
    }


def _color_paths(obj, prefix: str = ""):
    """(attribute string, value) for every colour set in a trace: each string (or
    list of strings) under a key ending in ``color``, at any depth of dicts."""
    for k, v in obj.items():
        path = f"{prefix}.{k}" if prefix else k
        if isinstance(v, dict):
            yield from _color_paths(v, path)
        elif k.endswith("color") and (isinstance(v, str) or
                                      (isinstance(v, list) and all(isinstance(x, str) for x in v))):
            yield path, v


def _dark_spec(fig_dict: dict, dark: dict | None, roles) -> dict:
    """Dark mode for the script: the template overrides, the role colours, and
    the figure's own dark edits (see "Dark mode" in the module docstring).

    ``colors`` maps each role's light value to its dark one; the script applies
    it to the layout in whatever state it is in (compact or not). Trace colours
    are matched here, since the data are big: ``traces`` holds, for each
    attribute, the traces it changes on, and its light (``off``) and dark
    (``on``) value on each (lists aligned with ``indices``), merged with the
    figure's own ``dark["traces"]``.
    """
    dark = dark or {}
    cmap = {r.light: r.dark for r in (*ROLES, *roles)}
    data = fig_dict.get("data", [])
    edits: dict[str, dict[int, tuple]] = {}
    for i, trace in enumerate(data):
        for path, value in _color_paths(trace):
            new = [cmap.get(x, x) for x in value] if isinstance(value, list) else cmap.get(value, value)
            if new != value:
                edits.setdefault(path, {})[i] = (value, new)
    for i, attrs in dark.get("traces", {}).items():
        for attr, value in attrs.items():
            edits.setdefault(attr, {})[int(i)] = (_get_path(data[int(i)], attr), value)
    traces = {}
    for attr in sorted(edits):
        indices = sorted(edits[attr])
        traces[attr] = {"indices": indices,
                        "off": [edits[attr][i][0] for i in indices],
                        "on": [edits[attr][i][1] for i in indices]}
    return {
        "template": pio.templates["blog_dark"].to_plotly_json(),
        "colors": cmap,
        "layout": dark.get("layout", {}),
        "traces": traces,
    }


def role_edits(fig_dict: dict, roles) -> dict:
    """Dark mode's colour edits, for a figure whose HTML :func:`figure_html` does
    not write (Stranded's simplex writes its own): every colour the figure sets
    to one of ``roles``' light values, with the role's dark value.

    ``traces`` is laid out like :func:`_dark_spec`'s: for each attribute, the
    traces it changes on (``indices``) and its light (``off``) and dark (``on``)
    value on each. ``layout`` maps each layout attribute string to
    ``[light, dark]``; the template and ``meta`` are left alone, and so are
    layout arrays (annotations, shapes), which such a figure would have to
    handle itself.
    """
    cmap = {r.light: r.dark for r in roles}

    def swap(value):
        return [cmap.get(x, x) for x in value] if isinstance(value, list) else cmap.get(value, value)

    edits: dict[str, dict[int, tuple]] = {}
    for i, trace in enumerate(fig_dict.get("data", [])):
        for path, value in _color_paths(trace):
            if swap(value) != value:
                edits.setdefault(path, {})[i] = (value, swap(value))
    traces = {attr: {"indices": sorted(e), "off": [e[i][0] for i in sorted(e)],
                     "on": [e[i][1] for i in sorted(e)]}
              for attr, e in sorted(edits.items())}
    layout = {k: v for k, v in fig_dict.get("layout", {}).items() if k not in ("template", "meta")}
    return {"traces": traces,
            "layout": {path: [value, swap(value)] for path, value in _color_paths(layout)
                       if swap(value) != value}}


def _figure_spec(fig_dict: dict, compact: dict | None, fit_column: bool,
                 dark: dict | None, roles) -> dict:
    """What the switching script needs for one figure: the touch interaction,
    the compact layout (None for a figure not drawn at the column's width) and
    dark mode."""
    return {"touch": _touch_spec(fig_dict.get("layout", {})),
            "compact": _compact_spec(fig_dict, compact) if fit_column else None,
            "dark": _dark_spec(fig_dict, dark, roles)}


_SWITCH_JS = r"""
window.blogkitFigures = window.blogkitFigures || (function () {
  var css = document.createElement('style');
  css.textContent = '.plotly-graph-div.blogkit-touch .modebar-container { display: none !important; }';
  document.head.appendChild(css);
  function clone(o) { return o === undefined ? undefined : JSON.parse(JSON.stringify(o)); }
  function isObj(o) { return o !== null && typeof o === 'object' && !Array.isArray(o); }
  function setPath(obj, path, value) {
    var t = [];
    path.replace(/([^.\[\]]+)|\[(\d+)\]/g, function (m, key, i) { t.push(key !== undefined ? key : +i); });
    for (var j = 0; j < t.length - 1; j++) {
      if (obj[t[j]] == null) obj[t[j]] = typeof t[j + 1] === 'number' ? [] : {};
      obj = obj[t[j]];
    }
    if (value === null) delete obj[t[t.length - 1]]; else obj[t[t.length - 1]] = clone(value);
  }
  function merge(obj, edits) {
    Object.keys(edits).forEach(function (k) { setPath(obj, k, edits[k]); });
  }
  function deepMerge(a, b) {
    Object.keys(b).forEach(function (k) {
      if (isObj(a[k]) && isObj(b[k])) deepMerge(a[k], b[k]); else a[k] = clone(b[k]);
    });
    return a;
  }
  // Swap each colour in `map` (light value -> dark value), under keys ending in
  // "color", everywhere but the template.
  function recolor(o, map) {
    if (Array.isArray(o)) { o.forEach(function (x) { recolor(x, map); }); return; }
    if (!isObj(o)) return;
    Object.keys(o).forEach(function (k) {
      var v = o[k];
      if (k === 'template') return;
      if (typeof v === 'string' && /color$/.test(k)) {
        if (Object.prototype.hasOwnProperty.call(map, v)) o[k] = map[v];
      } else if (Array.isArray(v) && /color$/.test(k)) {
        o[k] = v.map(function (x) { return Object.prototype.hasOwnProperty.call(map, x) ? map[x] : x; });
      } else recolor(v, map);
    });
  }
  function isDark() { return document.body.classList.contains('quarto-dark'); }
  function state(gd, spec) {
    var c = spec.compact, w = gd.getBoundingClientRect().width;
    var compact = !!c && w > 0 && w < c.below;
    return {compact: compact, touch: compact || window.matchMedia(spec.touch.query).matches,
            dark: !!spec.dark && isDark()};
  }
  // The whole layout for a state, from the desktop layout `base`: the compact
  // override, then the dark colours over it, then the touch interaction.
  function layoutFor(spec, base, st) {
    var L = clone(base);
    if (st.compact) merge(L, spec.compact.on.layout);
    if (st.dark) {
      L.template = deepMerge(clone(base.template) || {}, spec.dark.template);
      recolor(L, spec.dark.colors);
      merge(L, spec.dark.layout);
    }
    if (st.touch) merge(L, spec.touch.on);
    return L;
  }
  // What Plotly.relayout must change to take layout `a` to layout `b`: leaf
  // attributes, except that the template, arrays, and the items of
  // annotations, shapes and images go whole (relayout mis-indexes a mix of a
  // whole item and an edit to another). null removes an attribute.
  var WHOLE = {template: 1, annotations: 1, shapes: 1, images: 1};
  function diff(a, b, prefix, out) {
    var keys = {};
    Object.keys(a || {}).concat(Object.keys(b || {})).forEach(function (k) { keys[k] = 1; });
    Object.keys(keys).forEach(function (k) {
      var p = prefix ? prefix + '.' + k : k, x = a ? a[k] : undefined, y = b ? b[k] : undefined;
      if (!(prefix === '' && WHOLE[k]) && isObj(x) && isObj(y)) { diff(x, y, p, out); return; }
      if (JSON.stringify(x) !== JSON.stringify(y)) out[p] = y === undefined ? null : clone(y);
    });
    return out;
  }
  // The trace edits from state `a` to state `b`, as Plotly.update takes them:
  // one list per attribute, aligned with `indices` (undefined: leave as is).
  function traceEdits(spec, a, b) {
    var edits = {};
    function add(attr, i, v) { (edits[attr] = edits[attr] || {})[i] = v; }
    var c = spec.compact, d = spec.dark;
    if (c && a.compact !== b.compact) {
      var s = b.compact ? c.on.traces : c.off.traces;
      Object.keys(s).forEach(function (attr) {
        c.indices.forEach(function (i, j) { add(attr, i, s[attr][j]); });
      });
    }
    if (d && a.dark !== b.dark) {
      Object.keys(d.traces).forEach(function (attr) {
        var t = d.traces[attr];
        t.indices.forEach(function (i, j) { add(attr, i, (b.dark ? t.on : t.off)[j]); });
      });
    }
    var seen = {};
    Object.keys(edits).forEach(function (attr) { Object.keys(edits[attr]).forEach(function (i) { seen[i] = 1; }); });
    var indices = Object.keys(seen).map(Number).sort(function (x, y) { return x - y; });
    var update = {};
    Object.keys(edits).forEach(function (attr) {
      update[attr] = indices.map(function (i) { return edits[attr].hasOwnProperty(i) ? edits[attr][i] : undefined; });
    });
    return {update: update, indices: indices};
  }
  function mark(gd, spec, st) {
    gd.classList.toggle('blogkit-compact', st.compact);
    gd.classList.toggle('blogkit-touch', st.touch);
    gd.classList.toggle('blogkit-dark', st.dark);
    var h = spec.compact && (st.compact ? spec.compact.on : spec.compact.off).height;
    if (h != null) gd.style.height = h + 'px';
  }
  var DESKTOP = {compact: false, touch: false, dark: false};
  return {
    state: state,
    mark: mark,
    // Before the first draw: the layout for the figure's state, and its
    // traces set for it, so the first draw is already right.
    prepare: function (gd, spec, data, layout) {
      var st = state(gd, spec), base = clone(layout);
      mark(gd, spec, st);
      var t = traceEdits(spec, DESKTOP, st);
      Object.keys(t.update).forEach(function (attr) {
        t.indices.forEach(function (i, j) {
          var v = t.update[attr][j];
          if (v !== undefined) setPath(data[i], attr, v);
        });
      });
      return {st: st, base: base, layout: layoutFor(spec, base, st)};
    },
    // Afterwards: switch whenever the state changes (the plot's width crossing
    // the threshold, the input, or the page's mode).
    watch: function (gd, spec, fig) {
      var st = fig.st, base = fig.base;
      function update() {
        var want = state(gd, spec);
        if (want.compact === st.compact && want.touch === st.touch && want.dark === st.dark) return;
        var layout = diff(layoutFor(spec, base, st), layoutFor(spec, base, want), '', {});
        // Given a height, relayout also pins the plot's width (see _compact_spec).
        if ('height' in layout) layout.width = null;
        // Size the plot to its div now, not at its old width (see the docstring).
        if (want.compact !== st.compact) layout.autosize = true;
        var t = traceEdits(spec, st, want);
        st = want;
        mark(gd, spec, st);
        Plotly.update(gd, t.update, layout, t.indices);
      }
      if (spec.compact) new ResizeObserver(update).observe(gd);
      var mq = window.matchMedia(spec.touch.query);
      if (mq.addEventListener) mq.addEventListener('change', update);
      if (spec.dark) new MutationObserver(update).observe(document.body, {attributes: true, attributeFilter: ['class']});
    }
  };
})();
"""


def _switch_js() -> str:
    """``window.blogkitFigures``: the switching script, shared by every figure.

    ``state`` says which layout, colours and interaction a plot div should
    have: ``compact`` while its width is under the threshold (a div with no
    width yet, such as one in a hidden tab, is not compact: it switches once it
    is shown), ``touch`` (the touch interaction) on a touch screen or while
    compact, and ``dark`` while the page is in dark mode. ``mark`` sets the
    div's classes (``blogkit-touch`` hides the mode bar) and its height;
    ``prepare`` sets the figure up for its state before its first draw;
    ``watch`` switches the drawn figure whenever the state changes.
    """
    return _SWITCH_JS.lstrip("\n")


# --------------------------------------------------------------------------- #
#  One figure
# --------------------------------------------------------------------------- #
def _css_size(v, default: str) -> str:
    if v is None:
        return default
    try:
        return f"{float(v):g}px"
    except (TypeError, ValueError):
        return str(v)


def figure_html(
    fig: go.Figure,
    *,
    alt: str | None = None,
    div_id: str | None = None,
    config: dict | None = None,
    post_script: str | None = None,
    fit_column: bool = True,
    compact: dict | None = None,
    dark: dict | None = None,
    roles: tuple[Role, ...] = (),
) -> str:
    """The HTML for one figure: an optional labelled wrapper, the plot div, a script.

    Parameters
    ----------
    fig
        The figure. Serialized as :func:`plotly.io.to_html` does.
    alt
        The figure's text alternative (the cell's ``fig-alt``). Becomes
        ``role="img"`` and ``aria-label`` on the outer ``<div>``.
    div_id
        The plot div's id. Defaults to one derived from the figure's content,
        so re-rendering an unchanged figure writes identical HTML (and an
        unchanged ``_freeze/``).
    config
        plotly.js config, over the default ``{"responsive": True}``.
    post_script
        JavaScript run once the plot exists, with ``gd`` bound to the plot div.
    fit_column
        Draw a figure with a fixed ``layout.width`` at that width or the
        column's, whichever is narrower (see the module docstring). False keeps
        the fixed width at every window size.
    compact
        The figure's compact override (see "The compact layout" in the module
        docstring): ``{"layout": {...}, "traces": {index: {...}}}``. Applies
        only to a figure drawn at the column's width; one with no override of
        its own still switches to the touch interaction while compact. Every
        figure takes the touch interaction on a touch screen.
    dark
        The figure's own dark-mode edits, in the same format, for colours the
        template and the roles do not reach (see "Dark mode" in the module
        docstring).
    roles
        Scaffolding roles of the figure's own (``brand_plotly.Role``), mapped
        like ``brand_plotly.ROLES`` in dark mode.
    """
    fig_dict = fig.to_dict()
    layout = fig_dict.get("layout", {})
    template_layout = layout.get("template", {}).get("layout", {})
    max_width = ""
    if fit_column and layout.get("width") is not None and layout.get("autosize") is not False:
        design_width = layout.pop("width")   # plotly.js now takes the width from the div
        max_width = " max-width:100%;"
    jdata = to_json_plotly(fig_dict.get("data", []))
    jlayout = to_json_plotly(layout)
    jframes = to_json_plotly(fig_dict["frames"]) if fig_dict.get("frames") else None
    cfg = {"responsive": True}
    cfg.update(config or {})
    jconfig = json.dumps(cfg)
    jspec = to_json_plotly(_figure_spec(fig_dict, compact, bool(max_width), dark, roles))
    if div_id is None:
        h = hashlib.sha1((jdata + jlayout + (jframes or "") + jconfig + jspec).encode("utf-8")).hexdigest()
        div_id = f"plotly-{h[:12]}"
    if max_width:
        width = _css_size(design_width, "100%")
    else:
        width = _css_size(layout.get("width", template_layout.get("width")), "100%")
    height = _css_size(layout.get("height", template_layout.get("height")), "100%")

    then = ""
    if jframes:
        then += f".then(function (gd) {{ return Plotly.addFrames(gd, {jframes}).then(function () {{ return gd; }}); }})"
    if post_script:
        then += f".then(function (gd) {{\n{post_script}\n  return gd;\n}})"
    jid = json.dumps(div_id)
    # The div's classes and height are set as soon as it is parsed, so the
    # page reserves the right space before plotly.js arrives; the layout,
    # colours and interaction are chosen again at the first draw, in case the
    # width (or the page's mode) has changed since.
    script = (
        "(function () {\n"
        + _loader_js()
        + _switch_js()
        + "window.PLOTLYENV = window.PLOTLYENV || {};\n"
        f"var spec = {jspec};\n"
        f"var div = document.getElementById({jid});\n"
        "if (div) window.blogkitFigures.mark(div, spec, window.blogkitFigures.state(div, spec));\n"
        "window.blogkitPlotly.then(function (Plotly) {\n"
        f"  var gd = document.getElementById({jid});\n"
        "  if (!gd) return;\n"
        f"  var data = {jdata};\n"
        f"  var layout = {jlayout};\n"
        "  var fig = window.blogkitFigures.prepare(gd, spec, data, layout);\n"
        f"  return Plotly.newPlot(gd, data, fig.layout, {jconfig})"
        ".then(function (gd) { window.blogkitFigures.watch(gd, spec, fig); return gd; })"
        f"{then};\n"
        "});\n"
        "})();"
    )
    attrs = f' role="img" aria-label="{html.escape(alt, quote=True)}"' if alt else ""
    return (f"<div{attrs}>\n"
            f'<div id="{div_id}" class="plotly-graph-div" style="height:{height}; width:{width};{max_width}"></div>\n'
            f"<script>\n{script}\n</script>\n"
            "</div>")


class PageFigure(go.Figure):
    """A ``go.Figure`` that a notebook (and so Quarto) displays as :func:`figure_html`.

    Make one with :func:`page_figure`. Only the display hooks change: the
    figure is otherwise an ordinary ``go.Figure``. Both hooks are overridden,
    since Plotly's own ``_ipython_display_`` goes through ``pio.show`` and its
    notebook renderer, which would bring plotly.js and MathJax 2 back.
    """

    _blogkit_html: dict

    def _repr_mimebundle_(self, *args, **kwargs):
        return {"text/html": figure_html(self, **getattr(self, "_blogkit_html", {}))}

    def _ipython_display_(self):
        from IPython.display import display
        display(self._repr_mimebundle_(), raw=True)


def page_figure(
    fig: go.Figure,
    *,
    alt: str | None = None,
    config: dict | None = None,
    post_script: str | None = None,
    fit_column: bool = True,
    compact: dict | None = None,
    dark: dict | None = None,
    roles: tuple[Role, ...] = (),
) -> PageFigure:
    """``fig`` itself (not a copy), displayed through :func:`figure_html`.

    The arguments are :func:`figure_html`'s, kept on the figure until it is
    displayed.
    """
    fig.__class__ = PageFigure
    fig._blogkit_html = dict(alt=alt, config=config, post_script=post_script,
                             fit_column=fit_column, compact=compact, dark=dark, roles=roles)
    return fig


# --------------------------------------------------------------------------- #
#  A cell's fig-alt
# --------------------------------------------------------------------------- #
def fig_alt(label: str, qmd: str | Path = "index.qmd") -> str:
    """The ``#| fig-alt:`` text of the code cell labelled ``label`` in ``qmd``.

    Quarto strips a cell's ``#|`` options before the code reaches the kernel,
    so a cell cannot see its own ``fig-alt``; this reads it back from the post
    (the kernel runs in the post's folder, so the default path finds it), so
    the text lives in one place. Raises if the cell or its ``fig-alt`` is
    missing, which fails the render rather than shipping an unlabelled figure.
    """
    lines = Path(qmd).read_text(encoding="utf-8").split("\n")
    try:
        i = lines.index(f"#| label: {label}")
    except ValueError:
        raise ValueError(f"no cell labelled {label!r} in {qmd}") from None
    j, k = i, i
    while j > 0 and lines[j - 1].startswith("#|"):
        j -= 1
    while k + 1 < len(lines) and lines[k + 1].startswith("#|"):
        k += 1
    for ln in lines[j:k + 1]:
        m = re.match(r"#\|\s*fig-alt:\s*(.*)$", ln)
        if m:
            v = m.group(1).strip()
            return json.loads(v) if v.startswith('"') else v
    raise ValueError(f"cell {label!r} in {qmd} has no #| fig-alt")
