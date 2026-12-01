# Example: a blog

A small FastAPI + HTMX blog that fastapi-freeze freezes to a static site. It is published at
<https://listfold.github.io/fastapi-freeze/> by the [Pages workflow](../../.github/workflows/pages.yml).

It shows:

| Route | What it shows |
|---|---|
| `/` | a page with no parameters |
| `/list/{order}/` | a `Literal` path parameter; HTMX swaps the post list |
| `/posts/{slug}/` | `@freeze_values`: slugs that only the data knows, loaded in the lifespan |

Every link is built with `url_for(...).path`, so the site works at a domain root and under a
subpath such as `/fastapi-freeze/`.

This folder is its own uv project. It uses the fastapi-freeze in this checkout (`../..`), and it is
not part of the published package.

## Run it live

```bash
cd examples/blog
uv run uvicorn main:app --reload
```

Open <http://127.0.0.1:8000/>.

## Freeze it

```bash
uv run fastapi-freeze main:app -o dist --strict
uv run python -m http.server 8080 -d dist --bind 127.0.0.1
```

`--strict` fails the build on a skipped route or a broken link.

## Freeze it as GitHub Pages serves it

```bash
uv run fastapi-freeze main:app -o preview/fastapi-freeze --strict --base-path /fastapi-freeze
uv run python -m http.server 8080 -d preview --bind 127.0.0.1
```

Open <http://127.0.0.1:8080/fastapi-freeze/>.

## Add a post

Add `posts/<slug>.md` with a small header, a `---` line, then Markdown:

```
title: My post
date: 2026-12-01
summary: One line for the list.
---
The body, in Markdown.
```
