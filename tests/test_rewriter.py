"""Tests for generate_rewriter_script."""

from __future__ import annotations

from fastapi_freeze._introspect import discover_html_routes
from fastapi_freeze._rewriter import generate_rewriter_script


def test_contains_htmx_config_request(app):
    routes = discover_html_routes(app)
    script = generate_rewriter_script(routes)
    assert "htmx:configRequest" in script


def test_index_excluded(app):
    routes = discover_html_routes(app)
    script = generate_rewriter_script(routes)
    # The index route should not appear in the routes config
    # (it's handled separately, not rewritten)
    assert '"/"' not in script


def test_defaults_present(finite_app):
    routes = discover_html_routes(finite_app)
    script = generate_rewriter_script(routes)
    assert "defaults" in script


def test_valid_script_tags(app):
    routes = discover_html_routes(app)
    script = generate_rewriter_script(routes)
    assert script.startswith("<script>")
    assert script.endswith("</script>")


def test_search_not_in_rewriter(app):
    routes = discover_html_routes(app)
    script = generate_rewriter_script(routes)
    assert "/search" not in script


def test_nested_routes_with_same_leaf_get_distinct_prefixes():
    routes = [
        {"path": "/iphones/viz/content", "params": []},
        {"path": "/macbooks/viz/content", "params": []},
    ]
    script = generate_rewriter_script(routes)
    assert '"/_f/iphones/viz/content/"' in script
    assert '"/_f/macbooks/viz/content/"' in script
