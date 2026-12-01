"""Route discovery and parameter introspection via OpenAPI."""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable
from enum import Enum
from typing import Any

from fastapi import FastAPI
from fastapi.routing import APIRoute
from starlette.routing import compile_path

logger = logging.getLogger("fastapi_freeze")


_MARK = "__fastapi_freeze_values__"
UrlGen = Callable[[], Iterable[dict[str, Any]]]


def freeze_values(gen: UrlGen) -> Callable:
    """Mark a route with the function that lists the URLs to freeze for it.

    Use it when a path parameter's values come from data (e.g. slugs in a
    database), so its type cannot list them. `gen` returns one dict of path
    params per URL. It runs after the app's lifespan startup, so the
    database is available; pass the function itself, do not call it.

        @app.get("/item/{slug}/", response_class=HTMLResponse)
        @freeze_values(lambda: [{"slug": s} for s in all_slugs()])
        def item(slug: str): ...
    """
    if not callable(gen):
        raise TypeError("freeze_values needs a function; pass it without calling it")

    def mark(fn):
        # Same object, no wrapper, so it works above or below @app.get
        setattr(fn, _MARK, gen)
        return fn

    return mark


def route_generators(app: FastAPI) -> dict[str, UrlGen]:
    """Path -> generator for every GET route marked with freeze_values."""
    return {
        # path_format, like OpenAPI: "/x/{n}" for a route declared "/x/{n:int}"
        r.path_format: getattr(r.endpoint, _MARK)
        for r in app.routes
        if isinstance(r, APIRoute) and "GET" in r.methods and hasattr(r.endpoint, _MARK)
    }


def query_params(app: FastAPI, path: str) -> list[str]:
    """Names of the query parameters of a GET route, by its OpenAPI path."""
    op = app.openapi().get("paths", {}).get(path, {}).get("get", {})
    return [p["name"] for p in op.get("parameters", []) if p.get("in") == "query"]


def discover_html_routes(
    app: FastAPI, *, strict: bool = False, skip: Iterable[str] = ()
) -> list[dict[str, Any]]:
    """Return a list of HTML GET routes with their parameter metadata.

    Each entry: {path, params: [{name, values}, ...]}

    If strict=False (default), routes with query parameters or infinite
    path parameters are skipped with a warning. If strict=True, they raise
    ValueError.
    Paths in `skip` (those covered by a URL generator) are left out.
    """
    skip = set(skip)
    spec = app.openapi()
    routes: list[dict[str, Any]] = []

    for path, path_item in spec.get("paths", {}).items():
        if path in skip:
            continue
        get_op = path_item.get("get")
        if not get_op:
            continue

        # Check if route returns HTML
        responses = get_op.get("responses", {})
        content_types = []
        for resp in responses.values():
            content_types.extend(resp.get("content", {}).keys())
        if "text/html" not in content_types:
            continue

        try:
            params = _extract_params(get_op, spec)
        except ValueError as e:
            if strict:
                raise
            logger.warning("Skipping %s: %s", path, e)
            continue
        routes.append({"path": path, "params": params})

    return routes


def _extract_params(operation: dict, spec: dict) -> list[dict[str, Any]]:
    """Extract path parameters and their finite value sets from an operation."""
    params = []
    for p in operation.get("parameters", []):
        if p.get("in") == "query":
            raise ValueError(
                f"Query parameter '{p['name']}' cannot be frozen: a static host "
                "ignores the query string. Make it a path parameter."
            )
        if p.get("in") != "path":
            continue
        schema = _resolve_schema(p.get("schema", {}), spec)
        name = p["name"]
        values = _finite_values(schema)
        if values is None:
            raise ValueError(
                f"Parameter '{name}' has infinite type (schema: {schema}). "
                "Use Literal, Enum, bool or a bounded int, or list its values "
                "with @freeze_values."
            )
        params.append({"name": name, "values": values})
    return params


def _resolve_schema(schema: dict, spec: dict) -> dict:
    """Resolve $ref pointers in a schema."""
    if "$ref" in schema:
        ref_path = schema["$ref"].lstrip("#/").split("/")
        resolved = spec
        for part in ref_path:
            resolved = resolved[part]
        return resolved
    # Handle anyOf (FastAPI uses this for Optional/Literal types)
    if "anyOf" in schema:
        for variant in schema["anyOf"]:
            resolved = _resolve_schema(variant, spec)
            if resolved.get("type") != "null":
                if "default" in schema and "default" not in resolved:
                    resolved = {**resolved, "default": schema["default"]}
                return resolved
    return schema


def _finite_values(schema: dict) -> list[str] | range | None:
    """Return the finite set of values for a parameter, or None if infinite.

    Integer ranges stay lazy so a huge range fails the max_files check
    without first being built in memory.
    """
    if schema.get("enum"):
        return [str(v) for v in schema["enum"]]
    if schema.get("type") == "boolean":
        return ["true", "false"]
    if schema.get("type") == "integer":
        lo = schema.get("minimum")  # from ge=
        hi = schema.get("maximum")  # from le=
        exc_lo = schema.get("exclusiveMinimum")  # from gt=
        exc_hi = schema.get("exclusiveMaximum")  # from lt=
        if lo is None and exc_lo is not None:
            lo = exc_lo + 1
        if hi is None and exc_hi is not None:
            hi = exc_hi - 1
        if lo is not None and hi is not None:
            step = schema.get("multipleOf", 1)
            return range(lo, hi + 1, step)
    return None


def _as_path_value(v: Any) -> str:
    """Spell a value the way FastAPI parses it in a path segment."""
    if isinstance(v, bool):
        return str(v).lower()
    if isinstance(v, Enum):
        return str(v.value)
    return str(v)


def resolve_generators(
    url_generators: dict[str, Callable[[], Iterable[dict[str, str]]]],
) -> list[dict[str, Any]]:
    """Call URL generator functions and convert to route dicts.

    Each generator yields dicts of path params, one dict per URL to freeze.
    Each dict's keys must equal the route's path parameters. Exactly those
    URLs are frozen (duplicates dropped); they are kept in route["urls"].

    This is the fastapi-freeze equivalent of Frozen-Flask's URL generators.
    Generators run at freeze time (inside the TestClient context), so the
    database and other lifespan resources are available.
    """
    routes: list[dict[str, Any]] = []
    for path, gen_func in url_generators.items():
        keys = list(compile_path(path)[2])
        if not keys:
            raise ValueError(
                f"{path} has no path parameters; URL generators supply path "
                "parameter values only."
            )
        items = list(gen_func())
        if not items:
            logger.warning("Generator for %s yielded no items, skipping", path)
            continue
        urls: list[dict[str, str]] = []
        seen: set[tuple[str, ...]] = set()
        for item in items:
            if set(item) != set(keys):
                raise ValueError(
                    f"Generator for {path} yielded keys {sorted(item)}; "
                    f"expected its path parameters {sorted(keys)}."
                )
            url = {k: _as_path_value(item[k]) for k in keys}
            if tuple(url.values()) not in seen:
                seen.add(tuple(url.values()))
                urls.append(url)
        params = [{"name": k} for k in keys]
        routes.append({"path": path, "params": params, "urls": urls})
        logger.info("  Generator: %s -> %d URLs", path, len(urls))
    return routes
