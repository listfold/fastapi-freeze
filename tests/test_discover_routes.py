"""Tests for discover_html_routes."""

from __future__ import annotations

import pytest

from fastapi_freeze._introspect import discover_html_routes


def test_discovers_html_routes_only(app):
    routes = discover_html_routes(app)
    paths = [r["path"] for r in routes]
    # Should include HTML routes but not JSON-only /api/data
    assert "/api/data" not in paths
    # Should include / (index)
    assert "/" in paths


def test_skips_infinite_routes_by_default(app):
    routes = discover_html_routes(app)
    paths = [r["path"] for r in routes]
    # /search has q: str which is infinite — should be skipped
    assert "/search" not in paths


def test_strict_mode_raises_on_infinite(app):
    with pytest.raises(ValueError, match="infinite type"):
        discover_html_routes(app, strict=True)


def test_index_has_empty_params(app):
    routes = discover_html_routes(app)
    index = next(r for r in routes if r["path"] == "/")
    assert index["params"] == []


def test_correct_param_extraction(app):
    routes = discover_html_routes(app)
    widget = next(r for r in routes if r["path"] == "/widget")
    param_names = [p["name"] for p in widget["params"]]
    assert "color" in param_names
    assert "enabled" in param_names
    assert "size" in param_names


def test_discovers_all_finite_routes(app):
    routes = discover_html_routes(app)
    paths = sorted(r["path"] for r in routes)
    assert paths == ["/", "/optional", "/slider", "/widget"]
