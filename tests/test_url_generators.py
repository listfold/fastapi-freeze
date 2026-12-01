"""Tests for URL generator feature."""

from __future__ import annotations

import enum
from contextlib import asynccontextmanager

import pytest
from fastapi import FastAPI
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

    routes = resolve_generators({"/items/{slug}/": gen})
    assert len(routes) == 1
    assert routes[0]["path"] == "/items/{slug}/"
    assert routes[0]["params"] == [{"name": "slug"}]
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

    routes = resolve_generators({"/product/{color}/{size}/": gen})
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

    routes = resolve_generators({"/tags/{tag}/": gen})
    assert routes[0]["urls"] == [{"tag": "a"}, {"tag": "b"}]


def test_empty_generator_skipped():
    assert resolve_generators({"/empty/{x}/": lambda: iter([])}) == []


@pytest.mark.parametrize(
    "items",
    [
        [{"a": "1"}],  # missing b
        [{"a": "1", "b": "2", "c": "3"}],  # extra c
        [{"a": "1", "b": "2"}, {"a": "1"}],  # a later item differs
    ],
)
def test_keys_must_equal_the_path_params(items):
    with pytest.raises(ValueError, match="expected its path parameters"):
        resolve_generators({"/x/{a}/{b}/": lambda: items})


def test_generator_on_route_without_path_params_is_an_error():
    with pytest.raises(ValueError, match="no path parameters"):
        resolve_generators({"/item": lambda: [{"slug": "a"}]})


def test_generator_values_are_spelled_like_fastapi_parses_them():
    class Color(str, enum.Enum):
        red = "red"

    routes = resolve_generators(
        {"/x/{c}/{on}/{n}/": lambda: [{"c": Color.red, "on": True, "n": 3}]}
    )
    assert routes[0]["urls"] == [{"c": "red", "on": "true", "n": "3"}]


# ── Integration tests with freeze ────────────────────────────────────────────


def _make_app_with_str_param():
    """App with a str path param (infinite: skipped by OpenAPI introspection)."""
    app = FastAPI()

    @app.get("/", response_class=HTMLResponse)
    def index():
        return "<html><body><h1>Index</h1></body></html>"

    @app.get("/item/{slug}/", response_class=HTMLResponse)
    def item(slug: str):
        return f"<div>item={slug}</div>"

    return app


def test_generator_freezes_str_param_route(tmp_path):
    out = tmp_path / "dist"
    freeze(
        _make_app_with_str_param(),
        output_dir=str(out),
        url_generators={"/item/{slug}/": lambda: [{"slug": "alpha"}, {"slug": "beta"}]},
    )
    assert (out / "index.html").exists()
    assert (
        out / "item" / "alpha" / "index.html"
    ).read_text() == "<div>item=alpha</div>"
    assert (out / "item" / "beta" / "index.html").read_text() == "<div>item=beta</div>"


def test_generator_runs_after_lifespan(tmp_path):
    """Generators run inside the TestClient context, after lifespan startup."""
    lifespan_data = {}

    @asynccontextmanager
    async def lifespan(app):
        lifespan_data["started"] = True
        yield
        lifespan_data.clear()

    app = FastAPI(lifespan=lifespan)

    @app.get("/item/{slug}/", response_class=HTMLResponse)
    def item(slug: str):
        return f"<div>{slug}</div>"

    seen = {}

    def gen():
        seen["started"] = lifespan_data.get("started", False)
        yield {"slug": "test"}

    freeze(
        app, output_dir=str(tmp_path / "dist"), url_generators={"/item/{slug}/": gen}
    )
    assert seen["started"] is True


def test_generator_combined_with_openapi_routes(tmp_path):
    app = FastAPI()

    @app.get("/widget/{size}/", response_class=HTMLResponse)
    def widget(size: Size):
        return f"<div>size={size.value}</div>"

    @app.get("/item/{slug}/", response_class=HTMLResponse)
    def item(slug: str):
        return f"<div>item={slug}</div>"

    out = tmp_path / "dist"
    freeze(
        app,
        output_dir=str(out),
        url_generators={"/item/{slug}/": lambda: [{"slug": "one"}, {"slug": "two"}]},
    )
    assert (out / "widget" / "sm" / "index.html").exists()
    assert (out / "widget" / "lg" / "index.html").exists()
    assert (out / "item" / "one" / "index.html").exists()
    assert (out / "item" / "two" / "index.html").exists()


def test_generator_freezes_only_yielded_urls(tmp_path):
    app = FastAPI()

    @app.get("/item/{cat}/{id}/", response_class=HTMLResponse)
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
            "/item/{cat}/{id}/": lambda: [
                {"cat": "phones", "id": "1"},
                {"cat": "laptops", "id": "2"},
            ]
        },
    )
    files = sorted(str(p.relative_to(out)) for p in out.rglob("index.html"))
    assert files == ["item/laptops/2/index.html", "item/phones/1/index.html"]


# ── freeze_values decorator ──────────────────────────────────────────────────


def _decorated_app(order: str, path: str = "/item/{slug}/"):
    from fastapi_freeze import freeze_values

    app = FastAPI()
    gen = freeze_values(lambda: [{"slug": "a"}, {"slug": "b"}])

    def item(slug: str):
        return f"<div>{slug}</div>"

    if order == "below":  # @app.get above @freeze_values
        app.get(path, response_class=HTMLResponse)(gen(item))
    else:  # @freeze_values above @app.get
        gen(app.get(path, response_class=HTMLResponse)(item))
    return app


@pytest.mark.parametrize("order", ["below", "above"])
def test_decorated_route_is_frozen_even_in_strict_mode(order, tmp_path):
    out = tmp_path / "dist"
    freeze(_decorated_app(order), output_dir=str(out), strict=True)
    assert sorted(p.parent.name for p in out.rglob("index.html")) == ["a", "b"]


def test_decorated_route_with_a_convertor_is_found(tmp_path):
    # Starlette's r.path is "/item/{slug:str}/", OpenAPI's is "/item/{slug}/"
    out = tmp_path / "dist"
    freeze(
        _decorated_app("below", "/item/{slug:str}/"), output_dir=str(out), strict=True
    )
    assert (out / "item" / "a" / "index.html").exists()


def test_generator_given_twice_is_an_error(tmp_path):
    with pytest.raises(ValueError, match="both freeze_values and url_generators"):
        freeze(
            _decorated_app("below"),
            output_dir=str(tmp_path / "dist"),
            url_generators={"/item/{slug}/": lambda: [{"slug": "c"}]},
        )


def test_freeze_values_needs_a_function():
    from fastapi_freeze import freeze_values

    with pytest.raises(TypeError, match="needs a function"):
        freeze_values([{"slug": "a"}])


def test_url_generator_path_with_a_convertor(tmp_path):
    app = FastAPI()

    @app.get("/x/{n:int}/", response_class=HTMLResponse)
    def f(n: int):
        return str(n)

    out = tmp_path / "dist"
    gens = {"/x/{n:int}/": lambda: [{"n": 1}]}
    freeze(app, output_dir=str(out), url_generators=gens, strict=True)
    assert (out / "x" / "1" / "index.html").read_text() == "1"


def test_generator_route_with_a_query_param_is_skipped(tmp_path, caplog):
    app = FastAPI()

    @app.get("/", response_class=HTMLResponse)
    def index():
        return "<html><body>x</body></html>"

    @app.get("/item/{slug}/", response_class=HTMLResponse)
    def item(slug: str, sort: str = "a"):
        return slug + sort

    out = tmp_path / "dist"
    gens = {"/item/{slug}/": lambda: [{"slug": "a"}]}
    freeze(app, output_dir=str(out), url_generators=gens)
    assert not (out / "item").exists()
    assert "query parameters ['sort']" in caplog.text
    with pytest.raises(ValueError, match="query parameters"):
        freeze(app, output_dir=str(out), url_generators=gens, strict=True)
