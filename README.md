# fastapi-freeze

> "🌎🧑‍🚀 wait it's all a static site generator ... 🔫🧑‍🚀 always has been"

Now you can use your favorite full-stack framework as a static site generator.

Because FastAPI, through [Pydantic](https://pydantic.dev/docs/validation/latest/get-started/), records each route handler's parameter types (`Literal`, `Enum`, `bool`, an `int` bounded with `ge` and `le`) as a finite set of values in the OpenAPI schema (see [Supported types](#supported-types), and the example blog's [`Literal` route](examples/blog/main.py#L77-L81)).

fastapi-freeze takes the Cartesian product of those sets for each route, so it can render the complete, finite set of HTML responses ahead of time, instead of crawling for URLs or listing them by hand. Where a type cannot give a finite set, the data can: a route `/posts/{title}/` takes `title: str`, which allows endless values, but only the titles in your data have a page. Mark the route with `@freeze_values` and a function that lists those titles at build time (see [URL generators](#url-generators-data-driven-parameters), and the example blog's [post route](examples/blog/main.py#L84-L95)).

### Wait isn't this just a cache?

Yes basically.

To understand `fastapi-freeze`, imagine making all possible valid HTTP requests to your app's [REST](https://htmx.org/essays/rest-explained/) API, taking those HTML responses, putting them someplace (normally a build directory) and calling that the "static build".

Now you no longer need to do any computation to produce a valid response to a `GET` request, rather the system simply returns the HTML from the directory of static files.

Furthermore, with an exhaustive catalog of HTML fragments, "serving" your site becomes a matter of putting all those fragments in object storage/browser-storage/wherever rather than hosting a long running server process.

For example, take a look at [the example blog](https://listfold.github.io/fastapi-freeze/): a FastAPI + HTMX app in [`examples/blog`](examples/blog/), frozen and published on GitHub Pages.

With [HTMX](https://htmx.org/) we are not confined to monolithic HTML pages either, rather pages can be dynamically (on the client) composed from static HTML fragments that are swapped in and out of the DOM as app state changes. For example [paretoparty.com](https://paretoparty.com) is a frozen fastapi app with rich data visualizations and dynamic behavior.

### OK, what do I need to do to make my app compatible?

There are some details in that earlier answer that need some explaining and will help guide how you factor a FastAPI codebase to be "freezeable".

- You must have a [REST](https://htmx.org/essays/rest-explained/) API (in the truest sense - one that responds with HTML). Only routes that respond to `GET` and declare an HTML response (e.g. `response_class=HTMLResponse`) are freezeable.

- State lives in the URL path, not the query string. A static host looks files up by path and ignores `?query`, so fastapi-freeze freezes path parameters (`/posts/{author}/{title_slug}/`) and skips routes with query parameters, with a warning.
  - `fastapi-freeze` compiles the catalog of static HTML fragments into a directory tree that mirrors the app's URL paths. For example, the route `/blog/posts/{author}/{title_slug}/` becomes a static file `blog/posts/iain/hello-world/index.html`. A static host serves that file for `GET /blog/posts/iain/hello-world/`. So any HTTP GET request and therefore any client works with the fragments: a browser, `fetch`, HTMX, React, curl, or a crawler etc. (we like using [HTMX](https://htmx.org).

- Responses from the API must be finite. `fastapi-freeze` won't work if there are a lot of dynamically generated HTML fragments flying around (more than about 20,000 in total, the default `max_files` limit, which you can raise), so if you're making a spreadsheet app this isn't a good fit.
  - With diligent constraining of the types in the data models of your app you can get a finite OpenAPI spec (think preferring `enum` over `str`). See [Supported types](#supported-types).
  - Where that way of thinking isn't possible (like maybe you really need the title of your blog posts in the path of the 'get-blog-post' route) fastapi-freeze supports a `@freeze_values` decorator. [URL generators](#url-generators-data-driven-parameters) explains this more fully.
    - Conceptually, for a route whose path parameter could take infinitely many values (e.g. a `str`):
      1. You write a function that lists every value for which data exists, usually with a `SELECT` over the database.
      2. It returns an iterable of dicts, one dict of path parameters for each URL to freeze.
      3. fastapi-freeze calls it after the app's lifespan startup, so the database is ready, and freezes exactly those URLs.

- HTML can carry JSON, so you can also move the rendering of data-heavy views to the client, one view at a time. Put the data in a `<script type="application/json">` block, or better, in a static `.json` file that is fetched once. Client-side sorting and filtering also take those parameters out of the URL, so they no longer multiply the number of frozen files.

## Install

fastapi-freeze is not on PyPI yet. Install it from GitHub:

```bash
uv add git+https://github.com/listfold/fastapi-freeze
# or
pip install git+https://github.com/listfold/fastapi-freeze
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

`--max-files` (default 20,000, the Cloudflare Pages free-plan limit) stops a build that would write more HTML files than that.

## How it works

1. **Introspect** -- reads your app's OpenAPI schema to discover HTML GET routes
2. **Generate** -- after startup, calls the URL generator of each route marked with `@freeze_values` (or listed in `url_generators=`)
3. **Validate** -- checks that every route has only path parameters, each with a finite type (`bool`, `Enum`, `Literal`, bounded `int`) or a generator, and that the total stays within `max_files`
4. **Write** -- fetches every URL via `TestClient` and writes the response, unchanged, to `<url path>/index.html`
5. **Check links** -- reads `href`, `src` and `hx-get` in the frozen pages and warns about each local link with no frozen file, or with a query string on a frozen page (the host ignores it). These links work on the live app and 404 on a static host. URLs built in JavaScript are not seen.

Routes with query parameters (a static host ignores the query string) or infinite path parameters (e.g. `slug: str` without a generator) are skipped with a warning. Use `--strict` to fail instead, both for these routes and for broken links.

Declare each route with a trailing slash (`/items/{color}/`). A static host serves `items/red/index.html` at `/items/red/`, so the live app and the static site then answer the same URL. fastapi-freeze warns about a route with parameters and no trailing slash.

## Supported types

| Type | Example | Values |
|------|---------|--------|
| `bool` | `enabled: bool` | `true`, `false` |
| `Enum` | `color: Color` | enum members |
| `Literal` | `size: Literal["sm", "md", "lg"]` | literal values |
| Bounded `int` | `value: int = Path(ge=1, le=10)` | `1` through `10` |

These are path parameters, e.g. `@app.get("/widget/{color}/{enabled}/")`. The example blog's [`/list/{order}/` route](examples/blog/main.py#L63-L81) uses a `Literal`. Any other type (`str`, `float`, unbounded `int`) is considered infinite, unless the route has `@freeze_values`. Values must use only letters, digits, `_`, `.` and `-`.

## URL generators (data-driven parameters)

When a path parameter's values come from data (e.g. post slugs), its type is `str`, so OpenAPI cannot list the values and the route is skipped as infinite. A URL generator lists them instead. Mark the route with `@freeze_values`. This is the post route of the example blog: its [lifespan](examples/blog/main.py#L52-L57) and [`@freeze_values` route](examples/blog/main.py#L84-L95):

```python
from fastapi_freeze import freeze_values

@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.posts = load_posts(HERE / "posts")  # like connecting a database
    yield

def post_slugs():
    # Runs at freeze time, after lifespan startup, so app.state.posts exists
    return [{"slug": slug} for slug in app.state.posts]

@app.get("/posts/{slug}/", response_class=HTMLResponse, name="post")
@freeze_values(post_slugs)  # pass the function; do not call it
def post(request: Request, slug: str):
    ...
```

fastapi-freeze finds marked routes by itself, so the CLI needs no extra flag: `fastapi-freeze myapp.main:app`. `@freeze_values` works above or below `@app.get`.

A generator is a callable returning an iterable of dicts. Each dict holds the route's path parameters for one URL to freeze, and its keys must equal those parameters. Exactly those URLs are frozen. Values must use only letters, digits, `_`, `.` and `-`.

A generator replaces discovery for its route: if the route also has other path parameters (an Enum, a bool), each dict must include them too. Generators get no dependency injection, so reach the database through module state or `app.state`. Use one endpoint function per route, because a second `@freeze_values` on the same function replaces the first.

For a route you cannot decorate, pass the generator to `freeze()` instead: `freeze(app, url_generators={"/posts/{slug}/": post_slugs})`. Giving one path a generator both ways is an error.

This follows the same idea as [Frozen-Flask's URL generators](https://frozen-flask.readthedocs.io/en/latest/#url-generators) and Next.js's `generateStaticParams`: the function that lists the URLs is declared with the route.

**Alternative: dynamic Enum.** If your data is available at import time (e.g. a CSV), you can build a dynamic `Enum` at module level instead. The Enum appears in the OpenAPI schema and fastapi-freeze enumerates it like any other Enum. Prefer `@freeze_values` when the data needs lifespan startup (e.g. a database).

```python
import pandas as pd
from enum import Enum

# CSV is available at import time — no lifespan needed
df = pd.read_csv("products.csv")
ProductSlug = Enum("ProductSlug", {row["slug"]: row["slug"] for _, row in df.iterrows()}, type=str)

@app.get("/product/{slug}/", response_class=HTMLResponse)
def product(slug: ProductSlug):
    ...

# No generator needed: OpenAPI introspection discovers the Enum values
freeze(app, output_dir="dist")
```

## Partial freeze

Apps with a mix of finite and infinite routes work out of the box. Finite routes are pre-rendered; skipped routes are served dynamically by your FastAPI server (see [Deployment](#deployment)).

```
$ fastapi-freeze myapp:app -o dist
Skipping /search: Query parameter 'q' cannot be frozen: a static host ignores the query string. Make it a path parameter.
  /  -> 1 files
  /widget/{color}/{enabled}/{size}/  -> 18 files
  /slider/{value}/  -> 10 files

Done: 29 HTML files written to dist/
```

## Local development

### Preview the frozen site

The generated `dist/` uses absolute paths (`/posts/finite-urls/`, not `./posts/finite-urls/`), so opening `index.html` directly in a browser won't work — links will resolve against `file:///`. Use a local HTTP server instead:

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

### Fully static (GitHub Pages, Netlify, Cloudflare Pages, S3)

If all your routes are finite, the output is a complete static site. No server needed. The host only needs to serve `<path>/index.html` at `<path>/`, which every common static host does.

**S3** has two endpoints:
- The **website endpoint** (static website hosting, index document `index.html`) works as is.
- The **REST endpoint**, used by CloudFront in front of a private bucket, looks up exact object keys. CloudFront's default root object fixes `/` only. Add a CloudFront Function (viewer request) that serves `index.html` for each URL that ends in `/`:

  ```javascript
  function handler(event) {
    var request = event.request;
    if (request.uri.endsWith("/")) request.uri += "index.html";
    return request;
  }
  ```

### Deploy under a subpath (GitHub Pages project sites)

A GitHub Pages project site is served at `https://<user>.github.io/<repo>/`, so every link must start with `/<repo>`. The files keep their route paths: `dist/posts/finite-urls/index.html` is served at `/<repo>/posts/finite-urls/`. Give the prefix at build time:

```bash
fastapi-freeze myapp.main:app -o dist --base-path /my-repo
```

fastapi-freeze then renders each page the way `uvicorn --root-path /my-repo` would. Build every link with `url_for(...).path`, never a hard-coded path, as the example blog's [post list](examples/blog/templates/_list.html#L6-L15) and [stylesheet link](examples/blog/templates/base.html#L7) do:

```html
<a href="{{ url_for('post', slug=post.slug).path }}">{{ post.title }}</a>
<link rel="stylesheet" href="{{ url_for('static', path='style.css').path }}">
```

Without `.path`, `url_for` returns `http://testserver/...`. The link check reports that, and it reports any local link without the prefix.

| Deployment | `--base-path` |
|---|---|
| User or org Pages site (`<user>.github.io`), or a custom domain | none |
| Project Pages site (`<user>.github.io/<repo>/`) | `/<repo>` (in Actions: the `base_path` output of `actions/configure-pages`) |
| Any host, site in a subfolder | `/<subfolder>` |
| Frozen pages plus a live app on one origin | the same value as the live app's `--root-path` |

If the app sets `FastAPI(root_path=...)` itself, FastAPI applies it to every request, so it is used when `--base-path` is not given and cannot be turned off; giving both with different values is an error. Prefer `uvicorn --root-path` for a live app, so that the prefix stays a deployment setting.

The links are not relative (`../b/`), because a link inside an HTMX fragment resolves against the page's URL, not the fragment's.

To preview a subpath build locally, write it into a folder named like the prefix:

```bash
fastapi-freeze myapp.main:app -o preview/my-repo --base-path /my-repo
python -m http.server 8080 -d preview   # open http://localhost:8080/my-repo/
```

### CDN + origin fallback

The frozen URLs are the app's own URLs, so a fallback is ordinary path routing:

```
Client -> CDN -> [file exists?] -> static file (<path>/index.html)
                 [no file?]     -> origin FastAPI server, same URL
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

- [Blog](examples/blog/): a FastAPI + HTMX blog with a [`Literal` route](examples/blog/main.py#L77-L81) swapped by [HTMX](examples/blog/templates/_list.html#L6-L9), a [`@freeze_values` route](examples/blog/main.py#L84-L95), and [links that work under a subpath](examples/blog/templates/_list.html#L15). The [GitHub Actions workflow](.github/workflows/pages.yml) freezes it with `--strict` and publishes it at <https://listfold.github.io/fastapi-freeze/>.

## Prior art

- [Frozen-Flask](https://frozen-flask.readthedocs.io/) -- the original, for Flask. It finds URLs from `url_for` calls and URL generators. fastapi-freeze reads typed parameters from OpenAPI, and uses `@freeze_values` generators only where the values come from data.
- [Django-Distill](https://github.com/meeb/django-distill) -- similar concept for Django. Each URL pattern with parameters gets a function that lists its values (`distill_func`); `@freeze_values` is the same idea, needed only for data-driven parameters.

---

If fastapi-freeze is useful to you, a ⭐ on [GitHub](https://github.com/listfold/fastapi-freeze) helps others find it.
