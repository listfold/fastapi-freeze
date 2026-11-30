"""End-to-end tests for freeze()."""

from __future__ import annotations

from typing import Literal

import pytest
from fastapi import FastAPI
from fastapi.responses import HTMLResponse

from fastapi_freeze import freeze


def test_produces_correct_file_count(app, tmp_path):
    out = tmp_path / "dist"
    freeze(app, output_dir=str(out), verbose=False)
    html_files = list(out.rglob("*.html"))
    assert len(html_files) == 32


def test_index_has_rewriter(app, tmp_path):
    out = tmp_path / "dist"
    freeze(app, output_dir=str(out), verbose=False)
    index = (out / "index.html").read_text()
    assert "htmx:configRequest" in index
    assert "<script>" in index


def test_fragment_files_exist(app, tmp_path):
    out = tmp_path / "dist"
    freeze(app, output_dir=str(out), verbose=False)
    # Check widget fragments
    widget_dir = out / "_f" / "widget"
    assert widget_dir.exists()
    assert len(list(widget_dir.glob("*.html"))) == 18
    # Check slider fragments
    slider_dir = out / "_f" / "slider"
    assert slider_dir.exists()
    assert len(list(slider_dir.glob("*.html"))) == 10


def test_fragment_content_correct(app, tmp_path):
    out = tmp_path / "dist"
    freeze(app, output_dir=str(out), verbose=False)
    content = (out / "_f" / "widget" / "red_true_sm.html").read_text()
    assert "red" in content


def test_raises_on_empty_app(empty_app, tmp_path):
    out = tmp_path / "dist"
    with pytest.raises(ValueError, match="No HTML GET routes"):
        freeze(empty_app, output_dir=str(out), verbose=False)


def test_raises_on_max_exceeded(app, tmp_path):
    out = tmp_path / "dist"
    with pytest.raises(ValueError, match="exceeds max"):
        freeze(app, output_dir=str(out), max_files=5, verbose=False)


def test_skips_search_gracefully(app, tmp_path):
    out = tmp_path / "dist"
    freeze(app, output_dir=str(out), verbose=False)
    # /search should not generate any fragment directory
    search_dir = out / "_f" / "search"
    assert not search_dir.exists()


def test_strict_mode_fails_on_infinite(app, tmp_path):
    out = tmp_path / "dist"
    with pytest.raises(ValueError, match="infinite type"):
        freeze(app, output_dir=str(out), strict=True, verbose=False)


def test_nested_routes_same_leaf_do_not_collide(tmp_path):
    nested_app = FastAPI()

    @nested_app.get("/", response_class=HTMLResponse)
    def index():
        return "<html><body><a href='/a'>a</a><a href='/b'>b</a></body></html>"

    @nested_app.get("/a/viz/content", response_class=HTMLResponse)
    def a_content(mode: Literal["x", "y"] = "x"):
        return f"<div>a:{mode}</div>"

    @nested_app.get("/b/viz/content", response_class=HTMLResponse)
    def b_content(mode: Literal["x", "y"] = "x"):
        return f"<div>b:{mode}</div>"

    out = tmp_path / "dist"
    freeze(nested_app, output_dir=str(out), verbose=False)

    a_file = out / "_f" / "a" / "viz" / "content" / "x.html"
    b_file = out / "_f" / "b" / "viz" / "content" / "x.html"
    assert a_file.read_text() == "<div>a:x</div>"
    assert b_file.read_text() == "<div>b:x</div>"
    index_html = (out / "index.html").read_text()
    assert '"/_f/a/viz/content/"' in index_html
    assert '"/_f/b/viz/content/"' in index_html
