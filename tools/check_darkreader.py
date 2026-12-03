#!/usr/bin/env python3
"""Does the darkreader-lock tag keep Dark Reader off the site's pages?

Usage::

    uv run python tools/check_darkreader.py                          # post 1, 1440 and 390 px, light mode
    uv run python tools/check_darkreader.py --modes light dark
    uv run python tools/check_darkreader.py --site _layout/some-older-build

Readers using Brave's Night Mode on iOS see pages recoloured by a bundled copy
of Dark Reader (https://darkreader.org/), which made the text in post 1's
figure callouts nearly vanish. Every page carries ``<meta
name="darkreader-lock">`` (``include-in-header`` in ``_quarto.yml``), which
tells Dark Reader to leave the page alone.

First it checks the built files: every page in the site that has a ``<head>``
(the draft stubs Quarto writes have none) must carry the tag inside it.

Then it serves the site and loads the page in headless Chromium (Playwright)
three times, each in a fresh browser context:

* ``plain``: no Dark Reader;
* ``unlocked``: the page with its lock tag removed from the HTML before the
  browser sees it, then Dark Reader;
* ``locked``: the page as built, then Dark Reader.

"Then Dark Reader" means: inject the pinned copy of the darkreader npm package
in ``tools/_vendor/darkreader-<version>/`` (``VENDORED``; outside ``_site/``,
so it is never published), then call ``DarkReader.enable()`` with the
library's default theme, as an extension's content script would. The library's
own code honours the lock: the dynamic theme that ``enable()`` starts looks for
the tag before it touches the page.

In each case it records the computed colours (``color``, the background,
``fill``, ``stroke``, the four border colours, ``text-shadow`` and
``box-shadow``) of every element in the ``<body>`` except scripts and styles
(the test's injected ``<script>`` and Dark Reader's ``<style>`` copies would
otherwise shift every element after them), and
reads a set of named probes: the page's background and body text, the callouts
in ``fig-arithmetic_vs_geometric`` (their text, box and border, and the text's
contrast against its box) and parts of ``fig-risky_wealth`` (its paper, a
gridline, tick text, the median, a faint path). It screenshots
``fig-arithmetic_vs_geometric`` in each case.

Writes ``summary.md``, ``darkreader.json`` and the screenshots to ``--out``
(default ``_layout/darkreader/``). Exits 1 if a page lacks the tag, if the
locked case's colours differ from the plain case's on any element, or if the
unlocked case's do not (Dark Reader then did nothing, and the test shows
nothing either way).

Needs network access (MathJax and plotly.js load from their CDNs), and once::

    uv sync && uv run playwright install chromium
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_layout as cl  # noqa: E402  (site server, settle script, contrast maths)

DARKREADER_VERSION = "4.9.135"
#: The darkreader npm package's browser build (darkreader.js) and its licence,
#: from https://registry.npmjs.org/darkreader/-/darkreader-4.9.135.tgz
#: (integrity sha512-h/gmS/KzY8HgmsgOSFh7ssJnsC5ymuhIwZqxksPKCS1K400OUJyjDPZN1L2YIrzX+oezhVUNnCDZPfmPUvdJNA==).
VENDORED = Path(__file__).resolve().parent / "_vendor" / f"darkreader-{DARKREADER_VERSION}" / "darkreader.js"
LOCK_TAG = '<meta name="darkreader-lock">'
LOCK_RE = re.compile(r'<meta\s+name="darkreader-lock"\s*/?>\s*', re.I)
CASES = ("plain", "unlocked", "locked")
CALLOUT_FIGURE = "fig-arithmetic_vs_geometric"
OTHER_FIGURE = "fig-risky_wealth"


# --------------------------------------------------------------------------- #
#  The tag in the built files
# --------------------------------------------------------------------------- #
def pages_missing_lock(site: Path) -> tuple[list[str], list[str]]:
    """(pages checked, pages whose <head> lacks the lock tag), site-relative.

    Every .html file outside site_libs/ and _layout/ that has a <head>; Quarto's
    draft stubs (an empty <html>) have none and are skipped.
    """
    checked, missing = [], []
    for p in sorted(site.rglob("*.html")):
        rel = p.relative_to(site).as_posix()
        if rel.startswith(("site_libs/", "_layout/")):
            continue
        s = p.read_text(encoding="utf-8", errors="replace")
        head_end = s.find("</head>")
        if head_end < 0:
            continue
        checked.append(rel)
        if not LOCK_RE.search(s[:head_end]):
            missing.append(rel)
    return checked, missing


# --------------------------------------------------------------------------- #
#  In-page JavaScript
# --------------------------------------------------------------------------- #
# The library's UMD wrapper registers with an AMD loader or CommonJS if the page
# has one; shadowing those makes it set window.DarkReader whatever the page has.
def _inject_source() -> str:
    return ("(function (define, module, exports) {\n" + VENDORED.read_text(encoding="utf-8")
            + "\n}).call(window, undefined, undefined, undefined);\n")


ENABLE_JS = """
() => {
  DarkReader.setFetchMethod(window.fetch);
  DarkReader.enable();
  return true;
}
"""

# Computed colours of every element (Dark Reader's own additions left out), in
# document order, and the state Dark Reader leaves on <html>.
COLORS_JS = """
() => {
  const props = ['color', 'background-color', 'background-image', 'fill', 'stroke',
                 'border-top-color', 'border-right-color', 'border-bottom-color', 'border-left-color',
                 'text-shadow', 'box-shadow'];
  // Only what is drawn: the <body>'s elements, less scripts and styles (the
  // test's own injected <script>, and Dark Reader's <style> copies, would
  // otherwise shift every element after them).
  const skip = (e) => {
    const c = typeof e.className === 'string' ? e.className : (e.getAttribute('class') || '');
    return /(^|\\s)darkreader/.test(c) || /^(SCRIPT|STYLE|NOSCRIPT|TEMPLATE|LINK|META)$/.test(e.tagName);
  };
  const rows = [];
  for (const e of document.body.querySelectorAll('*')) {
    if (skip(e)) continue;
    const s = getComputedStyle(e);
    rows.push(props.map(p => s.getPropertyValue(p)).join('|'));
  }
  const de = document.documentElement;
  return {rows, mode: de.getAttribute('data-darkreader-mode'), scheme: de.getAttribute('data-darkreader-scheme'),
          styles: document.querySelectorAll('style.darkreader').length,
          marker: !!document.querySelector('meta[name="darkreader"]')};
}
"""

# Named probes: [name, colour, [background layers bottom to top] or null].
PROBES_JS = """
([calloutFig, otherFig]) => {
  const cs = (e) => getComputedStyle(e);
  const parse = (s) => {
    const m = s && s.match(/rgba?\\(([^)]+)\\)/);
    if (!m) return null;
    const p = m[1].split(/[\\s,\\/]+/).filter(Boolean).map(Number);
    return [p[0], p[1], p[2], p.length > 3 ? p[3] : 1];
  };
  const a = (c, x) => c ? [c[0], c[1], c[2], c[3] * x] : null;
  const out = [];
  const page = parse(cs(document.body).backgroundColor);
  out.push(['page background', page, null]);
  const para = document.querySelector('main p');
  if (para) out.push(['body text', parse(cs(para).color), [page]]);
  const paperOf = (gd) => parse(cs(gd.querySelector('svg.main-svg')).backgroundColor);
  const fig = document.getElementById(calloutFig);
  const gd = fig && fig.querySelector('.plotly-graph-div');
  if (gd) {
    const paper = paperOf(gd);
    out.push([calloutFig + ' paper', paper, [page]]);
    let k = 0;
    gd.querySelectorAll('.annotation').forEach(an => {
      const box = an.querySelector('rect.bg'), txt = an.querySelector('text.annotation-text');
      if (!box || !txt) return;
      const bs = cs(box);
      const fill = a(parse(bs.fill), +bs.fillOpacity);
      if (!fill || fill[3] === 0) return;           // a plain label, not a callout
      k += 1;
      const name = `${calloutFig} callout ${k} ('${txt.textContent.trim().slice(0, 24)}')`;
      out.push([name + ' text', a(parse(cs(txt).fill), +cs(txt).fillOpacity), [page, paper, fill]]);
      out.push([name + ' box', fill, [page, paper]]);
      out.push([name + ' border', a(parse(bs.stroke), +bs.strokeOpacity), [page, paper]]);
      const arrow = an.querySelector('.annotation-arrow-g path');
      if (arrow) out.push([name + ' arrow', a(parse(cs(arrow).stroke), +cs(arrow).strokeOpacity), [page, paper]]);
    });
  }
  const fig2 = document.getElementById(otherFig);
  const gd2 = fig2 && fig2.querySelector('.plotly-graph-div');
  if (gd2) {
    const paper = paperOf(gd2);
    out.push([otherFig + ' paper', paper, [page]]);
    const grid = gd2.querySelector('.gridlayer path');
    if (grid) out.push([otherFig + ' gridline', a(parse(cs(grid).stroke), +cs(grid).strokeOpacity), [page, paper]]);
    const tick = gd2.querySelector('.ytick text');
    if (tick) out.push([otherFig + ' tick text', a(parse(cs(tick).fill), +cs(tick).fillOpacity), [page, paper]]);
    const lines = [...gd2.querySelectorAll('.scatterlayer path.js-line')];
    const faint = lines[0], median = lines.find(l => +cs(l).strokeOpacity === 1 && cs(l).strokeWidth === '2.5px');
    if (median) out.push([otherFig + ' median line', parse(cs(median).stroke), [page, paper]]);
    if (faint) out.push([otherFig + ' faint path', a(parse(cs(faint).stroke), +cs(faint).strokeOpacity), [page, paper]]);
  }
  return out;
}
"""


# --------------------------------------------------------------------------- #
#  One case
# --------------------------------------------------------------------------- #
def run_case(browser, base_url: str, path: str, width: int, mode: str, case: str, out: Path) -> dict:
    ctx = browser.new_context(viewport={"width": width, "height": cl.VIEWPORT_HEIGHT},
                              device_scale_factor=1, color_scheme="light")
    if mode == "dark":
        ctx.add_init_script("try { localStorage.setItem('quarto-color-scheme', 'alternate'); } catch (e) {}")
    page = ctx.new_page()
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(str(e)[:300]))
    if case == "unlocked":
        def strip(route):
            resp = route.fetch()
            body = resp.text()
            route.fulfill(response=resp, body=LOCK_RE.sub("", body, count=1))
        page.route(base_url + path, strip)
    try:
        page.goto(base_url + path, wait_until="load", timeout=60000)
        try:
            page.wait_for_load_state("networkidle", timeout=20000)
        except Exception:
            pass
        page.mouse.move(0, 0)
        page.evaluate(cl.SETTLE_JS)
        locked = page.evaluate("() => !!document.querySelector('meta[name=\"darkreader-lock\"]')")
        if case != "plain":
            page.add_script_tag(content=_inject_source())
            page.evaluate(ENABLE_JS)
            # Dark Reader works asynchronously (stylesheets, then inline styles
            # as it finds them): wait until the colours stop changing.
            prev, colors = None, None
            for _ in range(20):
                page.wait_for_timeout(500)
                colors = page.evaluate(COLORS_JS)
                if prev is not None and colors["rows"] == prev["rows"]:
                    break
                prev = colors
        else:
            colors = page.evaluate(COLORS_JS)
        probes = page.evaluate(PROBES_JS, [CALLOUT_FIGURE, OTHER_FIGURE])
        shot = None
        fig = page.locator(f"#{CALLOUT_FIGURE}")
        if fig.count():
            page.add_style_tag(content="#quarto-header, .headroom { visibility: hidden !important; }")
            fig.scroll_into_view_if_needed()
            shot = out / f"{CALLOUT_FIGURE}_{width}_{mode}_{case}.png"
            fig.screenshot(path=str(shot))
    finally:
        ctx.close()
    return dict(case=case, width=width, mode=mode, lock_in_dom=locked, colors=colors, probes=probes,
                errors=errors, shot=shot.name if shot else None)


def compare(a: dict, b: dict) -> tuple[int, int]:
    """(elements whose computed colours differ, elements compared); a count
    mismatch counts every element as differing."""
    ra, rb = a["colors"]["rows"], b["colors"]["rows"]
    if len(ra) != len(rb):
        return max(len(ra), len(rb)), max(len(ra), len(rb))
    return sum(x != y for x, y in zip(ra, rb)), len(ra)


def probe_text(p) -> str:
    name, color, layers = p
    if color is None:
        return "-"
    s = cl.color_label(color)
    if layers:
        bg = cl.flatten(layers[0], layers[1:])
        s += f" ({cl.contrast_ratio(cl.composite(color, bg), bg):.2f}:1 on {cl.hex_of(bg)})"
    return s


def report(results: list[dict], checked: list[str], missing: list[str], path: str) -> tuple[str, list[str]]:
    failures = [f"no lock tag in the <head> of {m}" for m in missing]
    lines = [f"# Dark Reader {DARKREADER_VERSION} and the darkreader-lock tag", "",
             f"Library: `{VENDORED.relative_to(REPO_ROOT)}`, `DarkReader.enable()` with its default theme.", "",
             f"Lock tag in the built files: {len(checked) - len(missing)} of {len(checked)} pages "
             + ("(all)." if not missing else f"; missing in {', '.join(missing)}."), ""]
    lines += [f"- {c}" for c in checked]
    lines += ["", f"## {path}", ""]
    for key in dict.fromkeys((r["width"], r["mode"]) for r in results):
        rs = {r["case"]: r for r in results if (r["width"], r["mode"]) == key}
        plain, unlocked, locked = rs["plain"], rs["unlocked"], rs["locked"]
        d_lock, n = compare(locked, plain)
        d_open, _ = compare(unlocked, plain)
        lines += [f"### {key[0]} px, site in {key[1]} mode", "",
                  f"- unlocked: Dark Reader mode `{unlocked['colors']['mode']}`, "
                  f"{unlocked['colors']['styles']} Dark Reader style element(s); computed colours differ from "
                  f"the plain page on {d_open} of {n} elements.",
                  f"- locked: Dark Reader mode `{locked['colors']['mode']}`, "
                  f"{locked['colors']['styles']} Dark Reader style element(s); computed colours differ from "
                  f"the plain page on {d_lock} of {n} elements.", ""]
        if d_lock:
            failures.append(f"{key[0]} px, {key[1]}: with the lock, {d_lock} element(s) differ from the plain page")
        if not d_open:
            failures.append(f"{key[0]} px, {key[1]}: without the lock Dark Reader changed nothing (inconclusive)")
        names = [p[0] for p in plain["probes"]]
        lines += ["| probe | plain | unlocked | locked |", "|:--|:--|:--|:--|"]
        for i, nm in enumerate(names):
            cells = [probe_text(rs[c]["probes"][i]) if i < len(rs[c]["probes"]) else "-" for c in CASES]
            lines.append(f"| {nm} | " + " | ".join(cells) + " |")
        lines += ["", "Screenshots: " + ", ".join(f"`{rs[c]['shot']}`" for c in CASES if rs[c]["shot"]), ""]
        errs = sorted({e for c in CASES for e in rs[c]["errors"]})
        lines += [f"- page error: `{e}`" for e in errs]
    lines += ["", "Failures: " + ("none" if not failures else ""), ""] + [f"- {f}" for f in failures]
    return "\n".join(lines) + "\n", failures


def contact(out: Path, results: list[dict]) -> Path | None:
    from PIL import Image
    shots = [(r, out / r["shot"]) for r in results if r["shot"] and (out / r["shot"]).exists()]
    if not shots:
        return None
    keys = list(dict.fromkeys((r["width"], r["mode"]) for r, _ in shots))
    ims = {(r["width"], r["mode"], r["case"]): Image.open(p).convert("RGB") for r, p in shots}
    gap = 12
    col_w = [max((ims[(w, m, c)].width for (w, m) in keys if (w, m, c) in ims), default=0) for c in CASES]
    row_h = [max((ims[(w, m, c)].height for c in CASES if (w, m, c) in ims), default=0) for (w, m) in keys]
    sheet = Image.new("RGB", (sum(col_w) + gap * 4, sum(row_h) + gap * (len(keys) + 1)), (200, 200, 205))
    y = gap
    for (w, m), h in zip(keys, row_h):
        x = gap
        for c, cw in zip(CASES, col_w):
            if (w, m, c) in ims:
                sheet.paste(ims[(w, m, c)], (x, y))
            x += cw + gap
        y += h + gap
    path = out / "contact.png"
    sheet.save(path, optimize=True)
    return path


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Test that the darkreader-lock tag keeps Dark Reader off the site.")
    ap.add_argument("--site", type=Path, default=REPO_ROOT / "_site", help="built site (default: _site)")
    ap.add_argument("--page", default="posts/shannons-demon/index.html", help="site-relative page to load")
    ap.add_argument("--widths", nargs="+", type=int, default=[1440, 390])
    ap.add_argument("--modes", nargs="+", choices=cl.MODES, default=["light"],
                    help="the site's own colour scheme while Dark Reader runs (default: light)")
    ap.add_argument("--out", type=Path, default=REPO_ROOT / "_layout" / "darkreader")
    args = ap.parse_args(argv)
    if not VENDORED.is_file():
        ap.error(f"missing {VENDORED}")
    if not (args.site / args.page).is_file():
        ap.error(f"not in {args.site}: {args.page} (render the site first)")
    args.out.mkdir(parents=True, exist_ok=True)

    from playwright.sync_api import sync_playwright
    checked, missing = pages_missing_lock(args.site)
    results = []
    with cl.SiteServer(args.site) as srv, sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            for w in args.widths:
                for m in args.modes:
                    for case in CASES:
                        r = run_case(browser, srv.url, args.page, w, m, case, args.out)
                        results.append(r)
                        print(f"{w} {m} {case}: lock in DOM {r['lock_in_dom']}, "
                              f"Dark Reader mode {r['colors']['mode']}", file=sys.stderr)
        finally:
            browser.close()
    md, failures = report(results, checked, missing, args.page)
    sheet = contact(args.out, results)
    if sheet:
        md += f"\nContact sheet (columns: {', '.join(CASES)}): `{sheet.name}`\n"
    (args.out / "summary.md").write_text(md)
    (args.out / "darkreader.json").write_text(json.dumps(
        [dict({k: v for k, v in r.items() if k != "colors"},
              colors={k: v for k, v in r["colors"].items() if k != "rows"}, n_elements=len(r["colors"]["rows"]))
         for r in results], indent=1))
    print(md)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
