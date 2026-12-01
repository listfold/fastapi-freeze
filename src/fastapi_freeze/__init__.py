"""fastapi-freeze: Freeze a finite FastAPI app into a static site."""

from fastapi_freeze._core import freeze
from fastapi_freeze._introspect import freeze_values

__all__ = ["freeze", "freeze_values"]
