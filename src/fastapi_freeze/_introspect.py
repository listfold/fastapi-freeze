"""Route discovery and parameter introspection via OpenAPI."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI

logger = logging.getLogger("fastapi_freeze")


def discover_html_routes(app: FastAPI, *, strict: bool = False) -> list[dict[str, Any]]:
    """Return a list of HTML GET routes with their parameter metadata.

    Each entry: {path, params: [{name, values, default}, ...]}

    If strict=False (default), routes with infinite parameters are
    skipped with a warning. If strict=True, they raise ValueError.
    """
    spec = app.openapi()
    routes: list[dict[str, Any]] = []

    for path, path_item in spec.get("paths", {}).items():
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
        if p.get("in") != "query":
            continue
        schema = _resolve_schema(p.get("schema", {}), spec)
        name = p["name"]
        values = _finite_values(schema)
        if values is None:
            raise ValueError(
                f"Parameter '{name}' has infinite type (schema: {schema}). "
                "Use Literal, Enum, or bool to make it finite."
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


def _finite_values(schema: dict) -> list[str] | None:
    """Return the finite set of string values for a parameter, or None if infinite."""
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
            return [str(i) for i in range(lo, hi + 1, step)]
    return None
