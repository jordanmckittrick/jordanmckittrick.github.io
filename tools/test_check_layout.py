"""Tests for tools/check_layout.py.

Run with ``uv run python -m pytest tools/``. Most of these need no browser.
The MathJax wait is tested in headless Chromium on tiny pages served from a
temporary folder (no network), and those tests are skipped when Chromium is not
installed (``uv run playwright install chromium``); one of them sits through
the full 10 s wait, three times. The rest of the browser-driven measurements are
exercised by running the tool itself on a built site.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_layout  # noqa: E402

SITE = Path(__file__).resolve().parent / "_fixtures" / "site"


def test_page_path_forms():
    assert check_layout.page_path("stranded") == ("stranded", "posts/stranded/index.html")
    assert check_layout.page_path("posts/stranded/") == ("stranded", "posts/stranded/index.html")
    assert check_layout.page_path("posts/stranded/index.qmd") == ("stranded", "posts/stranded/index.html")
    assert check_layout.page_path("about.html") == ("about", "about.html")
    assert check_layout.page_path("posts/stranded/index.html") == ("stranded", "posts/stranded/index.html")


def test_default_pages_skip_drafts(tmp_path):
    for slug, draft in (("kept", "false"), ("held", "true"), ("unset", None)):
        d = tmp_path / "posts" / slug
        d.mkdir(parents=True)
        front = f"draft: {draft}\n" if draft else ""
        (d / "index.qmd").write_text(f"---\ntitle: \"{slug}\"\n{front}---\n\nText.\n")
    assert check_layout.default_pages(tmp_path) == ["kept", "unset"]


def test_bands():
    assert check_layout.bands([], 10) == ""
    assert check_layout.bands([700, 620, 640, 630, 900, 710], 10) == "620–640, 700–710, 900"


def test_sweep_widths_cover_320_to_1440_every_10():
    ws = check_layout.SWEEP_WIDTHS
    assert ws[0] == 320 and ws[-1] == 1440 and len(ws) == 113
    assert all(b - a == 10 for a, b in zip(ws, ws[1:]))


def test_width_failures():
    col = {"left": 100.0, "right": 500.0}
    fig = dict(id="fig-a", plot_outside=False, caption_outside=False, labels_outside=[])
    ok = dict(scrollWidth=600, viewport=600, column=col, figures=[fig])
    assert check_layout.width_failures(ok) == []
    wide = dict(ok, scrollWidth=640)
    assert check_layout.width_failures(wide) == ["page is 640 px wide in a 600 px viewport"]
    labels = [{"text": "δ1 (a1 = 2.0)", "left": 88.0, "right": 190.0},
              {"text": "δ2 (a2 = 1.0)", "left": 410.0, "right": 512.5}]
    out = check_layout.width_failures(dict(ok, figures=[dict(fig, labels_outside=labels, caption_outside=True)]))
    assert out[0] == "fig-a: caption outside the column"
    assert out[1].startswith("fig-a: 2 overlay label(s) outside the column, by up to 12.5 px")


def test_diff_against(tmp_path):
    from PIL import Image
    a, b = tmp_path / "a" / "plots", tmp_path / "b" / "plots"
    a.mkdir(parents=True)
    b.mkdir(parents=True)
    Image.new("RGB", (4, 3), (255, 255, 255)).save(a / "same.png")
    Image.new("RGB", (4, 3), (255, 255, 255)).save(b / "same.png")
    im = Image.new("RGB", (4, 3), (255, 255, 255))
    im.putpixel((1, 1), (250, 255, 255))
    im.save(a / "changed.png")
    Image.new("RGB", (4, 3), (255, 255, 255)).save(b / "changed.png")
    Image.new("RGB", (5, 3), (255, 255, 255)).save(a / "resized.png")
    Image.new("RGB", (4, 3), (255, 255, 255)).save(b / "resized.png")
    res = dict(check_layout.diff_against(tmp_path / "a", tmp_path / "b"))
    assert res["same.png"] == "identical"
    assert res["changed.png"].startswith("1 pixel(s) differ (max channel delta 5)")
    assert res["resized.png"].startswith("size differs")


# --------------------------------------------------------------------------- #
#  Contrast
# --------------------------------------------------------------------------- #
def test_contrast_ratio_known_values():
    cr = check_layout.contrast_ratio
    assert round(cr((255, 255, 255), (0, 0, 0)), 2) == 21.0
    assert round(cr((0x1c, 0x1c, 0x22), (255, 255, 255)), 2) == 16.95     # ink on white
    assert round(cr((255, 255, 255), (0x22, 0x22, 0x22)), 2) == 15.91     # white on the dark page
    assert round(cr((0x84, 0xcc, 0x16), (0x22, 0x22, 0x22)), 2) == 8.05   # lime on the dark page
    assert cr((10, 20, 30), (200, 100, 50)) == cr((200, 100, 50), (10, 20, 30))


def test_composite_rounds_like_the_browser():
    # ink at 55% on white paints as #828285: 3.83:1, where unrounded maths gives 3.82
    assert check_layout.composite((28, 28, 34, 0.55), (255, 255, 255)) == (0x82, 0x82, 0x85)
    assert check_layout.flatten((255, 255, 255, 1), []) == (255, 255, 255)
    assert check_layout.flatten((255, 255, 255, 1), [(0, 0, 0, 1), (255, 255, 255, 0.5)]) == (128, 128, 128)


def test_color_label_and_class():
    assert check_layout.color_label((117, 117, 247, 1)) == "#7575f7"
    assert check_layout.color_label((91, 95, 102, 0.06)) == "#5b5f66 @0.06"
    assert check_layout.color_class((117, 117, 247, 0.13)) == "data"           # the band
    assert check_layout.color_class((91, 95, 102, 1)) == "scaffolding"
    assert check_layout.color_class((91, 95, 102, 1), "caption") == "page text"


def _item(role, kind, fg, layers=(), halo=None):
    return [role, kind, list(fg), [list(x) for x in layers], halo and list(halo), ""]


def test_contrast_flags():
    white, dark = (255, 255, 255, 1), (34, 34, 34, 1)
    ev, flags = check_layout.evaluate_item, check_layout.contrast_flags
    light = ev(white, _item("tick text", "text", (91, 95, 102, 1)))
    # tick text on the dark page, unchanged: off by far more than 10%, and below 4.5:1
    assert flags(light, ev(dark, _item("tick text", "text", (91, 95, 102, 1)))) == [
        "scaffolding contrast -61%", "text below 4.5:1"]
    # remapped to #a5a5a5: same contrast, within 1%
    assert flags(light, ev(dark, _item("tick text", "text", (0xa5, 0xa5, 0xa5, 1)))) == []
    # black on white (21:1) becomes white on #222 (15.91:1, the most #222 allows): not flagged
    black_l = ev(white, _item("shape line", "line", (0, 0, 0, 1)))
    assert flags(black_l, ev(dark, _item("shape line", "line", (255, 255, 255, 1)))) == []
    # but a grey that falls as far short of it is
    assert flags(black_l, ev(dark, _item("shape line", "line", (220, 220, 220, 1)))) == [
        "scaffolding contrast -45%"]
    # on a white paper in dark mode: nothing changes
    assert flags(light, ev(dark, _item("tick text", "text", (91, 95, 102, 1), [white]))) == []
    # data colours keep their hue, whatever their contrast does
    lime_l = ev(white, _item("trace line", "line", (132, 204, 22, 1)))
    assert flags(lime_l, ev(dark, _item("trace line", "line", (132, 204, 22, 1)))) == []
    # a white halo on the dark page
    label_l = ev(white, _item("overlay label", "text", (28, 28, 34, 1), halo=(255, 255, 255, 1)))
    label_d = ev(dark, _item("overlay label", "text", (255, 255, 255, 1), halo=(255, 255, 255, 1)))
    assert flags(label_l, label_d) == ["halo ≠ background"]
    assert flags(light, None) == ["no counterpart in dark mode"]


def test_faint_line_overlaps():
    # post 1's spaghetti: 20 overlapping paths reach 3.32:1 on white
    e = check_layout.evaluate_item((255, 255, 255, 1), _item("trace line", "line", (91, 95, 102, 0.06)))
    assert [round(c, 2) for c in e["overlaps"]] == [1.09, 1.48, 3.32, 5.77]
    opaque = check_layout.evaluate_item((255, 255, 255, 1), _item("trace line", "line", (91, 95, 102, 1)))
    assert "overlaps" not in opaque


def test_contrast_rows_pair_light_with_dark():
    def load(mode, page_bg, items):
        l = check_layout.Load("p", 1440, mode)
        l.contrast = {"page_bg": list(page_bg), "figures": [{"id": "fig-a", "items": items}]}
        return l
    light = load("light", (255, 255, 255, 1), [_item("gridline", "line", (0xe9, 0xeb, 0xef, 1))] * 3
                 + [_item("paper", "area", (255, 255, 255, 1))])
    dark = load("dark", (34, 34, 34, 1), [_item("gridline", "line", (0x30, 0x30, 0x30, 1))] * 3
                + [_item("paper", "area", (255, 255, 255, 1))])
    rows = check_layout.contrast_rows([light, dark])
    grid = next(r for r in rows if r["role"] == "gridline")
    assert grid["count"] == 3 and grid["widths"] == {1440} and grid["flags"] == []
    assert grid["light"]["fg"] == "#e9ebef" and grid["dark"]["fg"] == "#303030"
    paper = next(r for r in rows if r["role"] == "paper")
    assert paper["flags"] == ["scaffolding contrast +1491%"]       # a white box on the dark page
    md = check_layout.contrast_markdown(rows, [1440])
    assert "fig-a:" in md and "Flagged: 1 row(s)." in md
    # a flag fails the run on a published page, and is reported only on a draft
    assert check_layout.contrast_failures(rows, {"p"}) == [
        "contrast: p fig-a paper: scaffolding contrast +1491% (1.00 → 15.91)"]
    assert check_layout.contrast_failures(rows, set()) == []
    assert "(fails the run)" in check_layout.contrast_markdown(rows, [1440], {"p"})
    assert "(draft: reported only)" in check_layout.contrast_markdown(rows, [1440], set())


def test_is_published(tmp_path):
    (tmp_path / "posts" / "held").mkdir(parents=True)
    (tmp_path / "posts" / "held" / "index.qmd").write_text("---\ntitle: \"held\"\ndraft: true\n---\n")
    (tmp_path / "about.qmd").write_text("---\ntitle: \"About\"\n---\n")
    assert not check_layout.is_published("posts/held/index.html", tmp_path)
    assert check_layout.is_published("about.html", tmp_path)
    assert check_layout.is_published("posts/no-source/index.html", tmp_path)


# --------------------------------------------------------------------------- #
#  The MathJax wait
# --------------------------------------------------------------------------- #
def test_settle_failures():
    assert check_layout.settle_failures({"mathjax": "none"}) == []
    assert check_layout.settle_failures({"mathjax": "started"}) == []
    assert check_layout.settle_failures({"mathjax": "did not start"}) == [
        "MathJax did not start: the page loads it, but it was not running after 10 s"]


PAGE = """<!doctype html><html><head><meta charset="utf-8">{script}</head>
<body><main><p>Text.</p></main></body></html>"""
# MathJax 3's interface as SETTLE_JS sees it: a startup promise that resolves.
FAKE_MATHJAX = "window.MathJax = {startup: {promise: Promise.resolve()}};"


@pytest.fixture(scope="module")
def browser():
    try:
        from playwright.sync_api import sync_playwright
        pw = sync_playwright().start()
    except Exception as e:  # noqa: BLE001
        pytest.skip(f"Playwright unavailable: {e}")
    try:
        b = pw.chromium.launch()
    except Exception as e:  # noqa: BLE001
        pw.stop()
        pytest.skip(f"Chromium unavailable: {e}")
    yield b
    b.close()
    pw.stop()


@pytest.fixture
def site(tmp_path):
    """Three pages: no MathJax; a MathJax script that 404s; a stand-in MathJax that starts."""
    (tmp_path / "none.html").write_text(PAGE.format(script=""))
    (tmp_path / "missing.html").write_text(PAGE.format(
        script='<script defer src="mathjax@3/es5/tex-chtml-full.js"></script>'))
    (tmp_path / "mathjax-fake.js").write_text(FAKE_MATHJAX)
    (tmp_path / "started.html").write_text(PAGE.format(script='<script defer src="mathjax-fake.js"></script>'))
    with check_layout.SiteServer(tmp_path) as srv:
        yield srv.url


def _settle(browser, url):
    ctx = browser.new_context()
    try:
        page = ctx.new_page()
        page.goto(url, wait_until="load")
        t = time.monotonic()
        res = page.evaluate(check_layout.SETTLE_JS)
        return res, time.monotonic() - t
    finally:
        ctx.close()


def test_settle_skips_the_wait_without_mathjax(browser, site):
    res, secs = _settle(browser, site + "none.html")
    assert res == {"mathjax": "none"}
    assert secs < 3                              # the frames and 400 ms pause, not 10 s
    load = check_layout.measure(browser, site, "none", "none.html", 820, "light", Path("."), False)
    assert load.failures == []


def test_settle_waits_for_mathjax_that_starts(browser, site):
    res, secs = _settle(browser, site + "started.html")
    assert res == {"mathjax": "started"}
    assert secs < 3


def test_mathjax_that_fails_to_load_still_fails(browser, site):
    res, secs = _settle(browser, site + "missing.html")
    assert res == {"mathjax": "did not start"}
    assert secs >= 10                            # waited the full 10 s first
    msg = check_layout.settle_failures(res)[0]
    load = check_layout.measure(browser, site, "missing", "missing.html", 820, "light", Path("."), False)
    assert msg in load.failures
    rows = check_layout.sweep(browser, site, "missing", "missing.html", [820])
    assert msg in rows[0]["failures"]
