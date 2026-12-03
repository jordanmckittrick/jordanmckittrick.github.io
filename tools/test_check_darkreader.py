"""Tests for the parts of tools/check_darkreader.py that need no browser.

Run with ``uv run python -m pytest tools/``.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_darkreader  # noqa: E402


def test_vendored_library_is_present():
    src = check_darkreader.VENDORED.read_text(encoding="utf-8")
    assert f"Dark Reader v{check_darkreader.DARKREADER_VERSION}" in src[:200]
    # the code DarkReader.enable() runs checks for the lock tag
    assert "meta[name=\"darkreader-lock\"]" in src
    assert (check_darkreader.VENDORED.parent / "LICENSE").is_file()


def test_pages_missing_lock(tmp_path):
    lock = check_darkreader.LOCK_TAG
    (tmp_path / "a.html").write_text(f"<html><head><title>a</title>\n{lock}\n</head><body></body></html>")
    (tmp_path / "b.html").write_text(f"<html><head></head><body>{lock}</body></html>")   # not in <head>
    (tmp_path / "stub.html").write_text("<html></html>")                                  # a draft stub
    for skipped in ("site_libs", "_layout"):
        (tmp_path / skipped).mkdir()
        (tmp_path / skipped / "x.html").write_text("<html><head></head></html>")
    (tmp_path / "posts" / "p").mkdir(parents=True)
    (tmp_path / "posts" / "p" / "index.html").write_text(f"<html><head>{lock}</head></html>")
    checked, missing = check_darkreader.pages_missing_lock(tmp_path)
    assert checked == ["a.html", "b.html", "posts/p/index.html"]
    assert missing == ["b.html"]


def test_lock_pattern_strips_one_tag():
    html = '<head>\n<meta name="darkreader-lock">\n<title>t</title></head>'
    assert check_darkreader.LOCK_RE.sub("", html, count=1) == "<head>\n<title>t</title></head>"
