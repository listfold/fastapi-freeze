"""End-to-end tests for freeze()."""

from __future__ import annotations

from typing import Literal

import pytest
from fastapi import FastAPI, Query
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
    content = (out / "_f" / "widget" / "red~true~sm.html").read_text()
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


def test_refuses_to_delete_a_foreign_directory(finite_app, tmp_path):
    (tmp_path / "keep.txt").write_text("precious")
    with pytest.raises(ValueError, match="not made by fastapi-freeze"):
        freeze(finite_app, output_dir=str(tmp_path), verbose=False)
    assert (tmp_path / "keep.txt").read_text() == "precious"


def test_rebuilds_its_own_output_directory(finite_app, tmp_path):
    out = tmp_path / "dist"
    freeze(finite_app, output_dir=str(out), verbose=False)
    (out / "stale.html").write_text("old")
    freeze(finite_app, output_dir=str(out), verbose=False)
    assert not (out / "stale.html").exists()


def test_values_containing_the_separator_do_not_collide(tmp_path):
    app = FastAPI()

    @app.get("/f", response_class=HTMLResponse)
    def f(x: Literal["a_b", "a"] = "a", y: Literal["c", "b_c"] = "c"):
        return f"{x}|{y}"

    out = tmp_path / "dist"
    freeze(app, output_dir=str(out), verbose=False)
    assert len(list((out / "_f" / "f").glob("*.html"))) == 4


def test_unsafe_value_is_rejected(tmp_path):
    app = FastAPI()

    @app.get("/g", response_class=HTMLResponse)
    def g(s: str):
        return s

    with pytest.raises(ValueError, match="cannot be a file name"):
        freeze(
            app,
            output_dir=str(tmp_path / "dist"),
            verbose=False,
            url_generators={"/g": lambda: [{"s": "../../escaped"}]},
        )
    assert not (tmp_path / "dist" / "escaped.html").exists()


def test_path_params_are_skipped_or_strict(tmp_path):
    app = FastAPI()

    @app.get("/", response_class=HTMLResponse)
    def index():
        return "<html><body>x</body></html>"

    @app.get("/p/{slug}", response_class=HTMLResponse)
    def p(slug: str):
        return slug

    out = tmp_path / "dist"
    freeze(app, output_dir=str(out), verbose=False)
    assert not (out / "_f" / "p").exists()
    with pytest.raises(ValueError, match="Path parameter"):
        freeze(app, output_dir=str(out), strict=True, verbose=False)


def test_huge_int_range_fails_fast(tmp_path):
    app = FastAPI()

    @app.get("/n", response_class=HTMLResponse)
    def n(v: int = Query(1, ge=0, le=10**19)):
        return "n"

    with pytest.raises(ValueError, match="exceeds max"):
        freeze(app, output_dir=str(tmp_path / "dist"), verbose=False)


def test_empty_int_range_is_skipped(tmp_path):
    app = FastAPI()

    @app.get("/", response_class=HTMLResponse)
    def index():
        return "<html><body>x</body></html>"

    @app.get("/n", response_class=HTMLResponse)
    def n(v: int = Query(5, ge=5, le=1)):
        return "n"

    out = tmp_path / "dist"
    freeze(app, output_dir=str(out), verbose=False)
    assert not (out / "_f" / "n").exists()


def test_script_goes_before_uppercase_body(tmp_path):
    app = FastAPI()

    @app.get("/", response_class=HTMLResponse)
    def index():
        return "<!DOCTYPE html><HTML><BODY>x</BODY></HTML>"

    out = tmp_path / "dist"
    freeze(app, output_dir=str(out), verbose=False)
    html = (out / "index.html").read_text()
    assert html.count("htmx:configRequest") == 1
    assert html.index("htmx:configRequest") < html.index("</BODY>")


def test_output_works_on_github_pages(tmp_path):
    app = FastAPI()

    @app.get("/", response_class=HTMLResponse)
    def index():
        return "<html><body>x</body></html>"

    @app.get("/nav", response_class=HTMLResponse)
    def nav():
        return "<nav>n</nav>"

    out = tmp_path / "dist"
    freeze(app, output_dir=str(out), verbose=False)
    assert (out / ".nojekyll").exists()
    # No dotfile fragment: Jekyll and some hosts do not serve dotfiles
    assert (out / "_f" / "nav" / "index.html").read_text() == "<nav>n</nav>"
    assert "(key || 'index')" in (out / "index.html").read_text()


def test_copies_every_static_mount(tmp_path):
    from fastapi.staticfiles import StaticFiles

    assets = tmp_path / "assets_src"
    assets.mkdir()
    (assets / "app.css").write_text("body{}")
    app = FastAPI()
    app.mount("/assets", StaticFiles(directory=assets), name="assets")

    @app.get("/", response_class=HTMLResponse)
    def index():
        return "<html><body>x</body></html>"

    out = tmp_path / "dist"
    freeze(app, output_dir=str(out), verbose=False)
    assert (out / "assets" / "app.css").read_text() == "body{}"


def test_warns_when_full_page_has_no_default(tmp_path, caplog):
    app = FastAPI()

    @app.get("/page", response_class=HTMLResponse)
    def page(mode: Literal["a", "b"]):
        return f"<html><body>{mode}</body></html>"

    freeze(app, output_dir=str(tmp_path / "dist"), verbose=False)
    assert "no page/index.html written" in caplog.text


def test_script_placement_survives_non_ascii(tmp_path):
    app = FastAPI()

    @app.get("/", response_class=HTMLResponse)
    def index():
        return "<html><body>İİİİ text</BODY></html>"

    out = tmp_path / "dist"
    freeze(app, output_dir=str(out), verbose=False)
    html = (out / "index.html").read_text()
    assert "İİİİ text<script>" in html
    assert html.endswith("</script>\n</BODY></html>")


def test_plain_pages_are_not_rewritten_to_fragments(tmp_path):
    app = FastAPI()

    @app.get("/", response_class=HTMLResponse)
    def index():
        return "<html><body>home</body></html>"

    @app.get("/about", response_class=HTMLResponse)
    def about():
        return "<html><body>about</body></html>"

    @app.get("/nav", response_class=HTMLResponse)
    def nav():
        return "<nav>n</nav>"

    out = tmp_path / "dist"
    freeze(app, output_dir=str(out), verbose=False)
    script = (out / "index.html").read_text()
    assert '"/about"' not in script  # served at about/index.html as is
    assert '"/nav"' in script  # fragment: rewritten to _f/nav/index.html
    assert (out / "about" / "index.html").exists()
