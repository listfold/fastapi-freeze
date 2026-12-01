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


def test_skips_query_and_infinite_routes_by_default(app, caplog):
    paths = [r["path"] for r in discover_html_routes(app)]
    assert "/search" not in paths  # query parameter
    assert "/items/{slug}/" not in paths  # str path parameter
    assert "Query parameter 'q'" in caplog.text
    assert "infinite type" in caplog.text


def test_strict_mode_raises(app):
    with pytest.raises(ValueError, match="infinite type|Query parameter"):
        discover_html_routes(app, strict=True)


def test_index_has_empty_params(app):
    routes = discover_html_routes(app)
    index = next(r for r in routes if r["path"] == "/")
    assert index["params"] == []


def test_correct_param_extraction(app):
    routes = discover_html_routes(app)
    widget = next(r for r in routes if r["path"] == "/widget/{color}/{enabled}/{size}/")
    param_names = [p["name"] for p in widget["params"]]
    assert "color" in param_names
    assert "enabled" in param_names
    assert "size" in param_names


def test_discovers_all_finite_routes(app):
    routes = discover_html_routes(app)
    paths = sorted(r["path"] for r in routes)
    assert paths == ["/", "/slider/{value}/", "/widget/{color}/{enabled}/{size}/"]
