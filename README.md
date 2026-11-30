# fastapi-freeze

Pre-render a finite FastAPI+HTMX app into a static site. Like [Frozen-Flask](https://frozen-flask.readthedocs.io/), but for FastAPI.

## Install

```bash
uv add fastapi-freeze
# or
pip install fastapi-freeze
```

## Quickstart

### Python API

```python
from fastapi_freeze import freeze
from myapp.main import app

freeze(app, output_dir="dist")
```

Progress goes to the `fastapi_freeze` logger at INFO. To see it, configure logging, e.g. `logging.basicConfig(level=logging.INFO)`.

`freeze` only deletes an existing output directory that it made itself (it holds a `.fastapi-freeze` marker). It refuses any other non-empty directory.

### CLI

```bash
fastapi-freeze myapp.main:app -o dist
fastapi-freeze myapp.main:app --strict --max-files 50000 -q
```

## How it works

1. **Introspect** -- reads your app's OpenAPI schema to discover HTML GET routes
2. **Validate** -- checks every query parameter has a finite type (`bool`, `Enum`, `Literal`, bounded `int`)
3. **Enumerate** -- generates every parameter combination and fetches the response via `TestClient`
4. **Rewrite** -- injects a `<script>` into `index.html` that rewrites HTMX requests to static file paths

Routes with infinite parameters (e.g. `q: str`) are automatically skipped with a warning. Use `--strict` to fail instead.

## Supported types

| Type | Example | Values |
|------|---------|--------|
| `bool` | `enabled: bool` | `true`, `false` |
| `Enum` | `color: Color` | enum members |
| `Literal` | `size: Literal["sm", "md", "lg"]` | literal values |
| Bounded `int` | `value: int = Query(ge=1, le=10)` | `1` through `10` |
| `Optional[T]` | `tag: Color \| None` | values of `T` (null skipped) |

Any other type (`str`, `float`, unbounded `int`) is considered infinite.

## URL generators (database-driven parameters)

When your route parameters come from a database (e.g. product slugs, phone models), OpenAPI introspection can't discover the values — the route uses `str` and gets skipped as infinite. URL generators solve this:

```python
from fastapi_freeze import freeze

# Generator runs at freeze time — DB is connected via lifespan
def product_slugs():
    slugs = db.execute("SELECT slug FROM products").fetchall()
    for row in slugs:
        yield {"slug": row[0]}

freeze(app, output_dir="dist", url_generators={
    "/product": product_slugs,
})
```

Each generator is a callable returning an iterable of `dict[str, str]`. Each dict is one set of query params = one URL to freeze. Generators run inside the `TestClient` context (after lifespan), so the database and other startup resources are available.

This is the fastapi-freeze equivalent of [Frozen-Flask's URL generators](https://frozen-flask.readthedocs.io/en/latest/#url-generators). The difference: Frozen-Flask requires explicit `@freezer.register_generator` registration. Here, generators are passed directly to `freeze()`.

**Alternative: dynamic Enum.** If your data is available at import time (e.g. a CSV), you can build a dynamic `Enum` at module level instead. The Enum appears in the OpenAPI schema and fastapi-freeze enumerates it like any other Enum. URL generators are preferred when data requires lifespan initialization.

```python
import pandas as pd
from enum import Enum

# CSV is available at import time — no lifespan needed
df = pd.read_csv("products.csv")
ProductSlug = Enum("ProductSlug", {row["slug"]: row["slug"] for _, row in df.iterrows()}, type=str)

@app.get("/product", response_class=HTMLResponse)
def product(slug: ProductSlug = Query(...)):
    ...

# No url_generators needed — OpenAPI introspection discovers the Enum values
freeze(app, output_dir="dist")
```

## Partial freeze

Apps with a mix of finite and infinite routes work out of the box. Finite routes are pre-rendered; infinite routes are skipped and served dynamically by your FastAPI server. The generated rewriter script only intercepts routes it knows about -- unknown routes pass through to the origin.

```
Frozen: 3 routes, 32 files
  /              -> 1 file
  /widget        -> 18 files
  /slider        -> 10 files
Skipped (infinite params): 1 route
  /search        -> parameter 'q' has infinite type
Completeness: 32/32 verified
```

## Local development

### Preview the frozen site

The generated `dist/` uses absolute paths (`/iphones`, not `./iphones`), so opening `index.html` directly in a browser won't work — links will resolve against `file:///`. Use a local HTTP server instead:

```bash
# with uv (no install needed)
uv run python -m http.server 8080 -d dist

# or with python directly
python3 -m http.server 8080 -d dist
```

Then open [http://localhost:8080](http://localhost:8080).

### Build + serve in one step

Add a script to your `pyproject.toml`:

```toml
[project.scripts]
serve-dist = "http.server:test"  # python -m http.server equivalent
```

Or add a recipe to your `justfile`:

```just
# Freeze and serve the static site locally
freeze:
    uv run fastapi-freeze myapp.main:app -o dist

serve: freeze
    uv run python -m http.server 8080 -d dist
```

## Deployment

### Fully static (GitHub Pages, Netlify, S3)

If all your routes are finite, the output is a complete static site. No server needed.

### CDN + origin fallback

```
Client -> CDN -> [frozen route?] -> static file (/_f/...)
                 [dynamic route?] -> origin FastAPI server
```

### Self-hosted (nginx)

```nginx
location / {
    try_files $uri $uri/index.html @app;
}
location @app {
    proxy_pass http://127.0.0.1:8000;
}
```

## Examples

- [Pareto Party](examples/paretoparty.md): a site with two product lines, written as 618 static HTML files.

## Guide

For a deeper dive into architecture patterns, pre-flight checklists, and anti-patterns, read the **[Freezable App Guide](GUIDE.md)** — based on the patterns behind [paretoparty](https://github.com/listfold/paretoparty), a fully static 3D interactive visualization built with fastapi-freeze.

## Prior art

- [Frozen-Flask](https://frozen-flask.readthedocs.io/) -- the original, for Flask. Requires URL generators. fastapi-freeze uses OpenAPI introspection instead.
- [Django-Distill](https://github.com/meeb/django-distill) -- similar concept for Django. Also requires manual URL registration.
