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

## Guide

For a deeper dive into architecture patterns, pre-flight checklists, and anti-patterns, read the **[Freezable App Guide](GUIDE.md)** — based on the patterns behind [paretoparty](https://github.com/listfold/paretoparty), a fully static 3D interactive visualization built with fastapi-freeze.

## Prior art

- [Frozen-Flask](https://frozen-flask.readthedocs.io/) -- the original, for Flask. Requires URL generators. fastapi-freeze uses OpenAPI introspection instead.
- [Django-Distill](https://github.com/meeb/django-distill) -- similar concept for Django. Also requires manual URL registration.
