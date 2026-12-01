"""End-to-end tests for freeze()."""

from __future__ import annotations

from typing import Literal

import pytest
from fastapi import FastAPI, Path
from fastapi.responses import HTMLResponse, RedirectResponse

from fastapi_freeze import freeze


def _page():
    return "<html><body>x</body></html>"


def test_produces_correct_file_count(app, tmp_path):
    out = tmp_path / "dist"
    freeze(app, output_dir=str(out))
    # / + widget 3·2·3 + slider 10
    assert len(list(out.rglob("*.html"))) == 29


def test_each_url_is_written_at_its_path(app, tmp_path):
    out = tmp_path / "dist"
    freeze(app, output_dir=str(out))
    assert (
        out / "index.html"
    ).read_text() == "<html><body><h1>Index</h1></body></html>"
    widget = out / "widget" / "red" / "true" / "sm" / "index.html"
    assert widget.read_text() == "<div>red True sm</div>"  # byte-identical, no script
    assert (out / "slider" / "10" / "index.html").read_text() == "<div>value=10</div>"
    assert not (out / "_f").exists()


def test_raises_on_empty_app(empty_app, tmp_path):
    with pytest.raises(ValueError, match="No HTML GET routes"):
        freeze(empty_app, output_dir=str(tmp_path / "dist"))


def test_raises_on_max_exceeded(app, tmp_path):
    with pytest.raises(ValueError, match="exceeds max"):
        freeze(app, output_dir=str(tmp_path / "dist"), max_files=5)


def test_query_and_infinite_routes_are_skipped(app, tmp_path, caplog):
    out = tmp_path / "dist"
    freeze(app, output_dir=str(out))
    assert not (out / "search").exists()
    assert not (out / "items").exists()
    assert "Query parameter 'q'" in caplog.text


def test_route_with_path_and_query_params_is_skipped(tmp_path):
    app = FastAPI()

    @app.get("/", response_class=HTMLResponse)
    def index():
        return _page()

    @app.get("/p/{mode}/", response_class=HTMLResponse)
    def p(mode: Literal["a", "b"], sort: Literal["x", "y"] = "x"):
        return mode + sort

    out = tmp_path / "dist"
    freeze(app, output_dir=str(out))
    assert not (out / "p").exists()
    with pytest.raises(ValueError, match="Query parameter 'sort'"):
        freeze(app, output_dir=str(out), strict=True)


def test_nested_routes_same_leaf_do_not_collide(tmp_path):
    app = FastAPI()

    @app.get("/a/viz/{mode}/", response_class=HTMLResponse)
    def a(mode: Literal["x", "y"]):
        return f"a:{mode}"

    @app.get("/b/viz/{mode}/", response_class=HTMLResponse)
    def b(mode: Literal["x", "y"]):
        return f"b:{mode}"

    out = tmp_path / "dist"
    freeze(app, output_dir=str(out))
    assert (out / "a" / "viz" / "x" / "index.html").read_text() == "a:x"
    assert (out / "b" / "viz" / "x" / "index.html").read_text() == "b:x"


def test_two_routes_writing_one_file_is_an_error(tmp_path):
    app = FastAPI()

    @app.get("/about/", response_class=HTMLResponse)
    def about():
        return "about"

    @app.get("/{page}/", response_class=HTMLResponse)
    def page(page: Literal["about", "faq"]):
        return page

    with pytest.raises(ValueError, match="output file already exists"):
        freeze(app, output_dir=str(tmp_path / "dist"))


def test_refuses_to_delete_a_foreign_directory(finite_app, tmp_path):
    (tmp_path / "keep.txt").write_text("precious")
    with pytest.raises(ValueError, match="not made by fastapi-freeze"):
        freeze(finite_app, output_dir=str(tmp_path))
    assert (tmp_path / "keep.txt").read_text() == "precious"


def test_rebuilds_its_own_output_directory(finite_app, tmp_path):
    out = tmp_path / "dist"
    freeze(finite_app, output_dir=str(out))
    (out / "stale.html").write_text("old")
    freeze(finite_app, output_dir=str(out))
    assert not (out / "stale.html").exists()


@pytest.mark.parametrize("value", ["..", ".", "a/b", "", "a%2F", "a b"])
def test_unsafe_value_is_rejected(value, tmp_path):
    app = FastAPI()

    @app.get("/g/{s}/", response_class=HTMLResponse)
    def g(s: str):
        return s

    out = tmp_path / "dist"
    with pytest.raises(ValueError, match="cannot be a path segment"):
        freeze(
            app, output_dir=str(out), url_generators={"/g/{s}/": lambda: [{"s": value}]}
        )
    # ".." would have written over the root index.html
    assert not (out / "index.html").exists()


def test_huge_int_range_fails_fast(tmp_path):
    app = FastAPI()

    @app.get("/n/{v}/", response_class=HTMLResponse)
    def n(v: int = Path(ge=0, le=10**19)):
        return "n"

    with pytest.raises(ValueError, match="exceeds max"):
        freeze(app, output_dir=str(tmp_path / "dist"))


def test_empty_int_range_is_skipped(tmp_path):
    app = FastAPI()

    @app.get("/", response_class=HTMLResponse)
    def index():
        return _page()

    @app.get("/n/{v}/", response_class=HTMLResponse)
    def n(v: int = Path(ge=5, le=1)):
        return "n"

    out = tmp_path / "dist"
    freeze(app, output_dir=str(out))
    assert not (out / "n").exists()


def test_warns_about_a_missing_trailing_slash(tmp_path, caplog):
    app = FastAPI()

    @app.get("/about", response_class=HTMLResponse)
    def about():
        return _page()

    @app.get("/x/{a}", response_class=HTMLResponse)
    def x(a: bool):
        return str(a)

    @app.get("/y/{a}/", response_class=HTMLResponse)
    def y(a: bool):
        return str(a)

    out = tmp_path / "dist"
    freeze(app, output_dir=str(out))
    assert "/x/{a} has no trailing slash" in caplog.text
    assert "/y/{a}/ has no" not in caplog.text
    assert "/about has no" not in caplog.text
    assert (out / "x" / "false" / "index.html").read_text() == "False"


def test_a_redirect_fails_the_build(tmp_path):
    app = FastAPI()

    @app.get("/old/{a}/", response_class=HTMLResponse)
    def old(a: bool):
        return RedirectResponse("/")

    with pytest.raises(Exception, match="307"):
        freeze(app, output_dir=str(tmp_path / "dist"))


def test_output_works_on_github_pages(finite_app, tmp_path):
    out = tmp_path / "dist"
    freeze(finite_app, output_dir=str(out))
    assert (out / ".nojekyll").exists()


def test_copies_every_static_mount(tmp_path):
    from fastapi.staticfiles import StaticFiles

    assets = tmp_path / "assets_src"
    assets.mkdir()
    (assets / "app.css").write_text("body{}")
    app = FastAPI()
    app.mount("/assets", StaticFiles(directory=assets), name="assets")

    @app.get("/", response_class=HTMLResponse)
    def index():
        return _page()

    out = tmp_path / "dist"
    freeze(app, output_dir=str(out))
    assert (out / "assets" / "app.css").read_text() == "body{}"


def test_library_does_not_configure_logging(finite_app, tmp_path):
    import logging

    for _ in range(2):
        freeze(finite_app, output_dir=str(tmp_path / "dist"))
    assert logging.getLogger("fastapi_freeze").handlers == []


def _linking_app(tmp_path):
    from fastapi.staticfiles import StaticFiles

    assets = tmp_path / "assets_src"
    assets.mkdir()
    (assets / "app.js").write_text("")
    app = FastAPI()
    app.mount("/static", StaticFiles(directory=assets), name="static")

    @app.get("/", response_class=HTMLResponse)
    def index():
        return """<html><body>
        <a href="/page/a/">ok</a> <a href="/page/b/#top">ok</a>
        <script src="/static/app.js?v=1"></script> <img src="/static/app.js">
        <a href="/pa%67e/a/">encoded</a> <a href="page/a/">relative</a>
        <a href="/page">no slash</a> <a href="#top">x</a>
        <a href="mailto:a@b.c">x</a> <img src="data:image/png;base64,AA">
        <script src="//cdn.example/x.js"></script> <a href="https://x.org/">x</a>
        <script>var u = "/nope/";</script>
        <div hx-get="/missing/"></div> <a href="/missing/#a">same</a>
        <a href="/static/app.js/">slash</a> <a href="/%2e%2e/secret.txt">up</a>
        <a href="/page/a/?sort=x">query</a>
        </body></html>"""

    @app.get("/page/", response_class=HTMLResponse)
    def page_index():
        return '<a href="../page/a/">up</a><a hx-get="/missing/">again</a>'

    @app.get("/page/{p}/", response_class=HTMLResponse)
    def page(p: Literal["a", "b"]):
        return p

    return app


def test_reports_links_with_no_frozen_file(tmp_path, caplog):
    (tmp_path / "secret.txt").write_text("outside dist/")
    freeze(_linking_app(tmp_path), output_dir=str(tmp_path / "dist"))
    broken = [r.getMessage() for r in caplog.records if "Broken link" in r.getMessage()]
    assert broken == [
        "Broken link: /missing/ (linked from / and 1 more)",
        "Broken link: /static/app.js/ (linked from /)",
        "Broken link: /%2e%2e/secret.txt (linked from /)",
        "Broken link: /page/a/?sort=x (linked from /)",
    ]


def test_strict_fails_on_a_broken_link(tmp_path):
    with pytest.raises(ValueError, match="Links with no frozen file"):
        freeze(_linking_app(tmp_path), output_dir=str(tmp_path / "dist"), strict=True)
