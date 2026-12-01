"""A small blog, written as an ordinary FastAPI + HTMX app.

Run it live:   uv run uvicorn main:app --reload
Freeze it:     uv run fastapi-freeze main:app -o dist
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Literal

import markdown
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from fastapi_freeze import freeze_values

HERE = Path(__file__).parent
templates = Jinja2Templates(directory=HERE / "templates")


@dataclass(frozen=True)
class Post:
    slug: str
    title: str
    date: date
    summary: str
    html: str


def load_posts(folder: Path) -> dict[str, Post]:
    """Read posts/*.md: a "key: value" header, a --- line, then Markdown."""
    posts = {}
    for path in sorted(folder.glob("*.md")):
        header, _, body = path.read_text().partition("\n---\n")
        meta = dict(line.split(": ", 1) for line in header.splitlines() if line)
        posts[path.stem] = Post(
            slug=path.stem,
            title=meta["title"],
            date=date.fromisoformat(meta["date"]),
            summary=meta["summary"],
            html=markdown.markdown(body, extensions=["fenced_code"]),
        )
    return posts


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Loaded at startup, like a database connection. fastapi-freeze calls
    # the URL generators after this runs, so they can read app.state.
    app.state.posts = load_posts(HERE / "posts")
    yield


app = FastAPI(lifespan=lifespan)
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")

Order = Literal["newest", "oldest"]


def sorted_posts(request: Request, order: Order) -> list[Post]:
    posts = request.app.state.posts.values()
    return sorted(posts, key=lambda p: p.date, reverse=order == "newest")


@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    ctx = {"posts": sorted_posts(request, "newest"), "order": "newest"}
    return templates.TemplateResponse(request, "index.html", ctx)


@app.get("/list/{order}/", response_class=HTMLResponse, name="post_list")
def post_list(request: Request, order: Order):
    """The post list alone: HTMX swaps it in when the order changes."""
    ctx = {"posts": sorted_posts(request, order), "order": order}
    return templates.TemplateResponse(request, "_list.html", ctx)


def post_slugs():
    # The slugs exist only in the data, so the type (str) cannot list them
    return [{"slug": slug} for slug in app.state.posts]


@app.get("/posts/{slug}/", response_class=HTMLResponse, name="post")
@freeze_values(post_slugs)
def post(request: Request, slug: str):
    if slug not in request.app.state.posts:
        raise HTTPException(404)
    ctx = {"post": request.app.state.posts[slug]}
    return templates.TemplateResponse(request, "post.html", ctx)
