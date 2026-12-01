"""Freezing for a site served under a URL prefix (e.g. a GitHub Pages project)."""

from __future__ import annotations

from typing import Literal

import pytest
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from fastapi_freeze import freeze
from fastapi_freeze._core import _base_path


def _app(tmp_path, root_path: str = "", links: str = "") -> FastAPI:
    assets = tmp_path / "assets_src"
    assets.mkdir(exist_ok=True)
    (assets / "s.css").write_text("body{}")
    app = FastAPI(root_path=root_path)
    app.mount("/static", StaticFiles(directory=assets), name="static")

    @app.get("/", response_class=HTMLResponse)
    def index(request: Request):
        post = request.url_for("post", slug="a").path
        css = request.url_for("static", path="s.css").path
        return f'<a href="{post}">a</a><link href="{css}">{links}'

    @app.get("/posts/{slug}/", response_class=HTMLResponse, name="post")
    def post(request: Request, slug: Literal["a", "b"]):
        # A relative link, and the path the app sees (like uvicorn --root-path)
        return f'<a href="../b/">b</a>{request.url.path}'

    return app


def test_links_get_the_prefix_and_files_do_not(tmp_path, caplog):
    out = tmp_path / "dist"
    freeze(_app(tmp_path), output_dir=str(out), base_path="/ff", strict=True)
    index = (out / "index.html").read_text()
    assert 'href="/ff/posts/a/"' in index
    assert 'href="/ff/static/s.css"' in index
    # The request carries the prefix, as it does behind a proxy
    assert (out / "posts" / "a" / "index.html").read_text().endswith("/ff/posts/a/")
    assert (out / "static" / "s.css").exists()
    assert "Broken link" not in caplog.text


def test_app_root_path_alone_is_used(tmp_path):
    out = tmp_path / "dist"
    freeze(_app(tmp_path, root_path="/ff"), output_dir=str(out), strict=True)
    assert 'href="/ff/posts/a/"' in (out / "index.html").read_text()


@pytest.mark.parametrize(
    "links, broken",
    [
        ('<a href="/posts/b/">no prefix</a>', "/posts/b/"),
        (
            '<a href="http://testserver/ff/posts/b/">x</a>',
            "http://testserver/ff/posts/b/",
        ),
    ],
)
def test_reports_links_that_miss_the_prefix(tmp_path, caplog, links, broken):
    freeze(_app(tmp_path, links=links), output_dir=str(tmp_path / "d"), base_path="/ff")
    assert f"Broken link: {broken} (linked from /)" in caplog.text


@pytest.mark.parametrize(
    "given, app_root, expected",
    [("", "", ""), ("/", "", ""), ("ff", "", "/ff"), ("/ff/", "", "/ff"),
     ("", "/ff", "/ff"), ("/a/b", "/a/b", "/a/b")],
)  # fmt: skip
def test_base_path_is_normalised(given, app_root, expected):
    assert _base_path(given, app_root) == expected


@pytest.mark.parametrize("root_path", ["/a/b/", "a"])
def test_an_app_root_path_not_like_slash_a_is_an_error(tmp_path, root_path):
    with pytest.raises(ValueError, match="must look like /a/b"):
        freeze(_app(tmp_path, root_path=root_path), output_dir=str(tmp_path / "d"))


def test_a_base_path_that_differs_from_the_app_root_path_is_an_error(tmp_path):
    with pytest.raises(ValueError, match="differs from the app's root_path"):
        freeze(
            _app(tmp_path, root_path="/x"),
            output_dir=str(tmp_path / "dist"),
            base_path="/ff",
        )
