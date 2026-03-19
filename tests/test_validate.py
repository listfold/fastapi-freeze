"""Tests for validate_finite."""

from __future__ import annotations

import pytest

from fastapi_freeze._introspect import discover_html_routes
from fastapi_freeze._validate import validate_finite


def test_returns_correct_total(app):
    routes = discover_html_routes(app)
    total = validate_finite(routes)
    # / = 1, /widget = 3*2*3 = 18, /slider = 10, /optional = 3 → total = 32
    assert total == 32


def test_raises_on_exceeding_max_files(app):
    routes = discover_html_routes(app)
    with pytest.raises(ValueError, match="exceeds max"):
        validate_finite(routes, max_files=5)


def test_annotates_cardinality(app):
    routes = discover_html_routes(app)
    validate_finite(routes)
    widget = next(r for r in routes if r["path"] == "/widget")
    assert widget["cardinality"] == 18
    slider = next(r for r in routes if r["path"] == "/slider")
    assert slider["cardinality"] == 10
