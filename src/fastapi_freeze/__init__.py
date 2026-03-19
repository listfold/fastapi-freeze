"""fastapi-freeze: Pre-render a finite FastAPI+HTMX app into a static site."""

from fastapi_freeze._core import freeze
from fastapi_freeze._introspect import discover_html_routes
from fastapi_freeze._validate import validate_finite

__all__ = ["freeze", "discover_html_routes", "validate_finite"]
