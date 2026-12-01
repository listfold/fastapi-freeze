"""Tests for URL generator feature."""

from __future__ import annotations

import enum
from contextlib import asynccontextmanager

import pytest
from fastapi import FastAPI, Query
from fastapi.responses import HTMLResponse

from fastapi_freeze import freeze
from fastapi_freeze._introspect import resolve_generators


class Size(str, enum.Enum):
    sm = "sm"
    lg = "lg"


# ── Unit tests for resolve_generators ────────────────────────────────────────


def test_single_param_generator():
    def gen():
        yield {"slug": "item-a"}
        yield {"slug": "item-b"}
        yield {"slug": "item-c"}

    routes = resolve_generators({"/items": gen})
    assert len(routes) == 1
    assert routes[0]["path"] == "/items"
    assert routes[0]["params"] == [{"name": "slug", "default": None}]
    assert routes[0]["urls"] == [
        {"slug": "item-a"},
        {"slug": "item-b"},
        {"slug": "item-c"},
    ]


def test_multi_param_generator():
    def gen():
        yield {"color": "red", "size": "sm"}
        yield {"color": "blue", "size": "lg"}
        yield {"color": "red", "size": "lg"}

    routes = resolve_generators({"/product": gen})
    assert len(routes) == 1
    # Exactly the yielded URLs, not every mix of colors and sizes
    assert routes[0]["urls"] == [
        {"color": "red", "size": "sm"},
        {"color": "blue", "size": "lg"},
        {"color": "red", "size": "lg"},
    ]


def test_deduplicates_values():
    def gen():
        yield {"tag": "a"}
        yield {"tag": "a"}
        yield {"tag": "b"}

    routes = resolve_generators({"/tags": gen})
    assert routes[0]["urls"] == [{"tag": "a"}, {"tag": "b"}]


def test_empty_generator_skipped():
    def gen():
        return iter([])

    routes = resolve_generators({"/empty": gen})
    assert routes == []


def test_multiple_generators():
    def gen_a():
        yield {"id": "1"}
        yield {"id": "2"}

    def gen_b():
        yield {"name": "foo"}

    routes = resolve_generators({"/a": gen_a, "/b": gen_b})
    assert len(routes) == 2
    paths = {r["path"] for r in routes}
    assert paths == {"/a", "/b"}


# ── Integration tests with freeze ────────────────────────────────────────────


def _make_app_with_str_param():
    """App with a str param route (infinite — skipped by OpenAPI introspection)."""
    app = FastAPI()

    @app.get("/", response_class=HTMLResponse)
    def index():
        return "<html><body><h1>Index</h1></body></html>"

    @app.get("/item", response_class=HTMLResponse)
    def item(slug: str = Query()):
        return f"<div>item={slug}</div>"

    return app


def test_generator_freezes_str_param_route(tmp_path):
    app = _make_app_with_str_param()
    out = tmp_path / "dist"

    def gen():
        yield {"slug": "alpha"}
        yield {"slug": "beta"}

    freeze(
        app,
        output_dir=str(out),
        url_generators={"/item": gen},
    )

    # Index file exists
    assert (out / "index.html").exists()

    # Generator route files exist
    frag_dir = out / "_f" / "item"
    assert (frag_dir / "alpha.html").exists()
    assert (frag_dir / "beta.html").exists()

    # Content is correct
    assert "item=alpha" in (frag_dir / "alpha.html").read_text()
    assert "item=beta" in (frag_dir / "beta.html").read_text()


def test_generator_runs_after_lifespan(tmp_path):
    """Verify generators run inside TestClient context (after lifespan)."""
    lifespan_data = {}

    @asynccontextmanager
    async def lifespan(app):
        lifespan_data["started"] = True
        yield
        lifespan_data.clear()

    app = FastAPI(lifespan=lifespan)

    @app.get("/", response_class=HTMLResponse)
    def index():
        return "<html><body><h1>Index</h1></body></html>"

    @app.get("/item", response_class=HTMLResponse)
    def item(slug: str = Query()):
        return f"<div>{slug}</div>"

    generator_saw_lifespan = {}

    def gen():
        # This runs inside TestClient context — lifespan should be active
        generator_saw_lifespan["started"] = lifespan_data.get("started", False)
        yield {"slug": "test"}

    freeze(
        app,
        output_dir=str(tmp_path / "dist"),
        url_generators={"/item": gen},
    )

    assert generator_saw_lifespan["started"] is True


def test_generator_route_in_rewriter(tmp_path):
    app = _make_app_with_str_param()
    out = tmp_path / "dist"

    def gen():
        yield {"slug": "alpha"}

    freeze(
        app,
        output_dir=str(out),
        url_generators={"/item": gen},
    )

    # Rewriter script should include the generator route
    index_html = (out / "index.html").read_text()
    assert "/item" in index_html
    assert "slug" in index_html


def test_generator_combined_with_openapi_routes(tmp_path):
    """Generator routes coexist with OpenAPI-discovered routes."""
    app = FastAPI()

    @app.get("/", response_class=HTMLResponse)
    def index():
        return "<html><body><h1>Index</h1></body></html>"

    @app.get("/widget", response_class=HTMLResponse)
    def widget(size: Size):
        return f"<div>size={size.value}</div>"

    @app.get("/item", response_class=HTMLResponse)
    def item(slug: str = Query()):
        return f"<div>item={slug}</div>"

    out = tmp_path / "dist"

    def gen():
        yield {"slug": "one"}
        yield {"slug": "two"}

    freeze(
        app,
        output_dir=str(out),
        url_generators={"/item": gen},
    )

    # OpenAPI route files
    assert (out / "_f" / "widget" / "sm.html").exists()
    assert (out / "_f" / "widget" / "lg.html").exists()

    # Generator route files
    assert (out / "_f" / "item" / "one.html").exists()
    assert (out / "_f" / "item" / "two.html").exists()


def test_generator_freezes_only_yielded_urls(tmp_path):
    app = FastAPI()

    @app.get("/item", response_class=HTMLResponse)
    def item(cat: str, id: str):
        if (cat, id) not in {("phones", "1"), ("laptops", "2")}:
            from fastapi import HTTPException

            raise HTTPException(404)
        return f"{cat}{id}"

    out = tmp_path / "dist"
    freeze(
        app,
        output_dir=str(out),
        url_generators={
            "/item": lambda: [
                {"cat": "phones", "id": "1"},
                {"cat": "laptops", "id": "2"},
            ]
        },
    )
    files = sorted(p.name for p in (out / "_f" / "item").glob("*.html"))
    assert files == ["laptops~2.html", "phones~1.html"]


def test_generator_values_are_spelled_like_the_browser():
    class Color(str, enum.Enum):
        red = "red"

    routes = resolve_generators({"/x": lambda: [{"c": Color.red, "on": True, "n": 3}]})
    assert routes[0]["urls"] == [{"c": "red", "on": "true", "n": "3"}]


# ── freeze_values decorator ──────────────────────────────────────────────────


def _decorated_app(order: str):
    from fastapi_freeze import freeze_values

    app = FastAPI()
    gen = freeze_values(lambda: [{"slug": "a"}, {"slug": "b"}])

    def item(slug: str):
        return f"<div>{slug}</div>"

    if order == "below":  # @app.get above @freeze_values
        app.get("/item", response_class=HTMLResponse)(gen(item))
    else:  # @freeze_values above @app.get
        gen(app.get("/item", response_class=HTMLResponse)(item))
    return app


@pytest.mark.parametrize("order", ["below", "above"])
def test_decorated_route_is_frozen_even_in_strict_mode(order, tmp_path):
    out = tmp_path / "dist"
    freeze(_decorated_app(order), output_dir=str(out), strict=True)
    assert sorted(p.name for p in (out / "_f" / "item").glob("*.html")) == [
        "a.html",
        "b.html",
    ]


def test_generator_given_twice_is_an_error(tmp_path):
    with pytest.raises(ValueError, match="both freeze_values and url_generators"):
        freeze(
            _decorated_app("below"),
            output_dir=str(tmp_path / "dist"),
            url_generators={"/item": lambda: [{"slug": "c"}]},
        )


def test_freeze_values_needs_a_function():
    from fastapi_freeze import freeze_values

    with pytest.raises(TypeError, match="needs a function"):
        freeze_values([{"slug": "a"}])


def test_generator_on_path_param_route_is_an_error():
    with pytest.raises(ValueError, match="query parameters only"):
        resolve_generators({"/p/{slug}": lambda: [{"slug": "a"}]})
