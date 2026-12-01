"""Fixture FastAPI app with finite + infinite routes."""

from __future__ import annotations

import enum
from typing import Literal

import pytest
from fastapi import FastAPI, Path
from fastapi.responses import HTMLResponse, JSONResponse


class Color(str, enum.Enum):
    red = "red"
    green = "green"
    blue = "blue"


def create_test_app() -> FastAPI:
    app = FastAPI()

    @app.get("/", response_class=HTMLResponse)
    def index():
        return "<html><body><h1>Index</h1></body></html>"

    @app.get("/widget/{color}/{enabled}/{size}/", response_class=HTMLResponse)
    def widget(
        color: Color,
        enabled: bool,
        size: Literal["sm", "md", "lg"],
    ):
        return f"<div>{color.value} {enabled} {size}</div>"

    @app.get("/slider/{value}/", response_class=HTMLResponse)
    def slider(value: int = Path(ge=1, le=10)):
        return f"<div>value={value}</div>"

    @app.get("/items/{slug}/", response_class=HTMLResponse)
    def item(slug: str):
        return f"<div>item={slug}</div>"

    @app.get("/search", response_class=HTMLResponse)
    def search(q: str):
        return f"<div>search={q}</div>"

    @app.get("/api/data", response_class=JSONResponse)
    def api_data():
        return {"data": [1, 2, 3]}

    return app


@pytest.fixture
def app():
    return create_test_app()


@pytest.fixture
def finite_app():
    """App with only frozen routes: no query or infinite parameters."""
    app = FastAPI()

    @app.get("/", response_class=HTMLResponse)
    def index():
        return "<html><body><h1>Index</h1></body></html>"

    @app.get("/widget/{color}/{enabled}/{size}/", response_class=HTMLResponse)
    def widget(
        color: Color,
        enabled: bool,
        size: Literal["sm", "md", "lg"],
    ):
        return f"<div>{color.value} {enabled} {size}</div>"

    return app


@pytest.fixture
def empty_app():
    """App with no HTML routes."""
    app = FastAPI()

    @app.get("/api/data", response_class=JSONResponse)
    def api_data():
        return {"data": [1, 2, 3]}

    return app
