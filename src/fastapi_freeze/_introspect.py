"""Route discovery and parameter introspection via OpenAPI."""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable
from enum import Enum
from typing import Any

from fastapi import FastAPI
from fastapi.routing import APIRoute

logger = logging.getLogger("fastapi_freeze")


_MARK = "__fastapi_freeze_values__"
UrlGen = Callable[[], Iterable[dict[str, Any]]]


def freeze_values(gen: UrlGen) -> Callable:
    """Mark a route with the function that lists the URLs to freeze for it.

    Use it when a query parameter's values come from data (e.g. slugs in a
    database), so its type cannot list them. `gen` returns one dict of query
    params per URL. It runs after the app's lifespan startup, so the
    database is available; pass the function itself, do not call it.

        @app.get("/item", response_class=HTMLResponse)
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
        r.path: getattr(r.endpoint, _MARK)
        for r in app.routes
        if isinstance(r, APIRoute) and "GET" in r.methods and hasattr(r.endpoint, _MARK)
    }


def discover_html_routes(
    app: FastAPI, *, strict: bool = False, skip: Iterable[str] = ()
) -> list[dict[str, Any]]:
    """Return a list of HTML GET routes with their parameter metadata.

    Each entry: {path, params: [{name, values, default}, ...]}

    If strict=False (default), routes with infinite parameters are
    skipped with a warning. If strict=True, they raise ValueError.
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
    """Extract query parameters and their finite value sets from an operation."""
    params = []
    for p in operation.get("parameters", []):
        if p.get("in") == "path":
            raise ValueError(f"Path parameter '{p['name']}' is not supported.")
        if p.get("in") != "query":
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
        default = schema.get("default")
        params.append({"name": name, "values": values, "default": default})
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


def _as_query_value(v: Any) -> str:
    """Spell a value the way it appears in a browser's query string."""
    if isinstance(v, bool):
        return str(v).lower()
    if isinstance(v, Enum):
        return str(v.value)
    return str(v)


def resolve_generators(
    url_generators: dict[str, Callable[[], Iterable[dict[str, str]]]],
) -> list[dict[str, Any]]:
    """Call URL generator functions and convert to route dicts.

    Each generator yields dicts of query params — one dict per URL to freeze.
    Exactly those URLs are frozen (duplicates dropped); they are kept in
    route["urls"]. route["params"] lists the keys in the first item's order,
    which is the order the rewriter script joins values in.

    This is the fastapi-freeze equivalent of Frozen-Flask's URL generators.
    Generators run at freeze time (inside the TestClient context), so the
    database and other lifespan resources are available.
    """
    routes: list[dict[str, Any]] = []
    for path, gen_func in url_generators.items():
        if "{" in path:
            raise ValueError(f"{path}: URL generators supply query parameters only")
        items = list(gen_func())
        if not items:
            logger.warning("Generator for %s yielded no items, skipping", path)
            continue
        keys = list(items[0])
        urls: list[dict[str, str]] = []
        seen: set[tuple[str, ...]] = set()
        for item in items:
            if set(item) != set(keys):
                raise ValueError(
                    f"Generator for {path} yielded keys {sorted(item)}; "
                    f"expected {sorted(keys)} like its first item."
                )
            url = {k: _as_query_value(item[k]) for k in keys}
            if tuple(url.values()) not in seen:
                seen.add(tuple(url.values()))
                urls.append(url)
        params = [{"name": k, "default": None} for k in keys]
        routes.append({"path": path, "params": params, "urls": urls})
        logger.info("  Generator: %s -> %d URLs", path, len(urls))
    return routes
