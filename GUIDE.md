# The Freezable App: architecture patterns for fastapi-freeze

## What this document is

A guide for developers evaluating whether their FastAPI app is a good fit for fastapi-freeze. Based on the patterns that make [paretoparty](https://github.com/listfold/paretoparty) work as a fully static site — a 3D interactive visualization with sorting, filtering, and real-time Pareto analysis, all served from static files with zero backend.

---

## The core insight: HTMX makes static sites feel like SPAs

Traditional static sites serve full pages. SPAs serve a shell and fetch data via APIs. HTMX unlocks a third option: **static sites that swap pre-rendered HTML fragments**, giving SPA-like interactivity without JavaScript frameworks or live servers.

The pattern:

```
User clicks control
  → HTMX fires GET request to /iphones/viz/content?price_field=launch_price_usd&use_tco=true
  → Rewriter intercepts, rewrites URL to /_f/iphones/viz/content/launch_price_usd~true~false~false.html
  → HTMX fetches that static file from the host (S3, GitHub Pages, CDN, etc.)
  → Host returns pre-rendered HTML fragment (just like serving an image or CSS file)
  → HTMX swaps fragment into the page
  → JavaScript reads embedded data from the new fragment
  → UI updates (chart reloads, table re-renders)
```

Every possible state is pre-rendered at build time. For Pareto Party that is 618 HTML files (a 19 MB `dist/` with its assets), and they sit on a static host. **Fragments are fetched on demand** — each user interaction is one HTTP request to a static file. Only the states the user actually visits get downloaded, not all of them upfront. The initial `index.html` arrives with the default fragments already inlined (Jinja2 includes them at build time), so the first render needs no additional requests.

No Python server, no database, no backend process. The static host serves pre-rendered files. The rewriter script is the only "routing" — a few lines of JavaScript that translates HTMX request URLs into static file paths.

---

## The five patterns of a freezable app

### 1. Fragment-first templates

The page is a **static shell** with **swappable content regions**. HTMX replaces fragments, not full pages.

```
index.html (static shell — header, nav, controls, chart container)
├── _content.html (swappable fragment — chart data, stats)
└── _table.html   (swappable fragment — sortable data table)
```

**How pareto does it:**
- `index.html` contains the page layout, control form, and Three.js chart container — this never changes between interactions
- `<div id="content">` and `<div id="table-wrap">` are the swap targets
- HTMX attributes on the form drive fragment loading:
  ```html
  <form id="controls" hx-get="/iphones/viz/content" hx-target="#content" hx-trigger="change">
  ```
- Table column headers trigger their own swaps:
  ```html
  <a hx-get="/iphones/viz/table?sort_by=price&sort_dir=desc" hx-target="#table-wrap" hx-include="#controls">
  ```

**Why it matters for freezing:** Each fragment is a self-contained HTML response. fastapi-freeze can pre-render every fragment variant and store it as a static file. The rewriter maps HTMX requests to these files.

**Guideline:** Structure your app so that dynamic content lives in fragments (partial templates), not in the page shell. The shell loads once; fragments swap on interaction.

### Full-page routes vs fragment routes

fastapi-freeze distinguishes between two types of HTML routes:

**Full-page routes** return complete HTML documents (`<!DOCTYPE html>`, `<html>`, `</body>`). These are navigated to directly via `<a href="/iphones">` or by typing a URL in the browser. They extend a base template that includes `<head>`, scripts, and the full page shell. Examples: `/`, `/iphones`, `/about`.

**Fragment routes** return HTML partials — no `<html>` wrapper, just the content that HTMX swaps into the page. These are only reached via HTMX `hx-get` requests, never by direct navigation. Examples: `/iphones/viz/content`, `/iphones/viz/table`.

```
Full-page routes:                    Fragment routes:
  /           → index.html             /iphones/viz/content → _f/iphones/viz/content/*.html
  /iphones    → iphones/index.html     /iphones/viz/table   → _f/iphones/viz/table/*.html
```

**How fastapi-freeze handles this:** At freeze time, it checks the first 500 characters of each response, ignoring case, for `<!doctype`, `<html` or `<body` to determine the route type. Full-page routes are written as `{path}/index.html` (directly navigable on any static host) with the rewriter script injected. Fragment routes are written to `_f/` only, reached via the HTMX rewriter.

**Full-page routes with query params** are possible but uncommon. When they exist, the default-params version is written as `{path}/index.html` for direct navigation (if that request fails, fastapi-freeze logs a warning and writes no page), and all param combinations are written to `_f/` for HTMX rewriting — same as fragments.

**Why it matters:** If full-page routes only lived in `_f/`, users couldn't navigate to them directly — clicking `<a href="/iphones">` would 404 on a static host. The `index.html` fallback ensures every full-page route is a valid URL.

### 2. Embedded data in HTML

Data needed by client-side JavaScript is **embedded in the HTML fragment**, not fetched from a separate API endpoint.

```html
<!-- In _content.html -->
<script type="application/json" id="chart-data">
{
    "phones": {{ phones_json | tojson }},
    "criteriaBounds": {{ criteria_bounds_json | tojson }}
}
</script>
```

```javascript
// In scatter3d.js
const data = JSON.parse(document.getElementById("chart-data").textContent);
loadData(data.phones, data.criteriaBounds);
```

**How pareto does it:**
- The route handler queries DuckDB, computes Pareto frontiers and performance scores, then passes the full dataset to the Jinja2 template
- The template embeds the dataset as a `<script type="application/json">` block
- JavaScript reads the embedded JSON on page load AND after each HTMX swap (via `htmx:afterSwap` event)
- The 3D chart, tooltips, and detail panels all render from this embedded data
- **Zero fetch() calls to any API endpoint**

**Why it matters for freezing:** If JavaScript fetches data from a separate API, those endpoints also need to be frozen (or the chart breaks). Embedding data in the HTML means each frozen fragment is completely self-contained.

**Guideline:** Pass data to templates and embed it in the HTML. Use `<script type="application/json">` for structured data that JavaScript needs. Avoid `fetch()` calls to your own API from the frontend.

### 3. Finite parameter types

Every query parameter that drives content variation must have a **finite, enumerable set of values**. This is what enables exhaustive pre-rendering.

| Type | Freezable | Example | Combinations |
|------|-----------|---------|-------------|
| `bool` | Yes | `use_tco: bool` | 2 |
| `Enum` | Yes | `color: Color` | len(enum) |
| `Literal` | Yes | `size: Literal["sm","md","lg"]` | len(literals) |
| Bounded `int` | Yes | `value: int = Query(ge=1, le=10)` | hi - lo + 1 |
| `Optional[T]` | Yes | `tag: Color \| None` | len(T values) |
| `str` | **No** | `q: str` | Infinite |
| `float` | **No** | `rate: float` | Infinite |
| Unbounded `int` | **No** | `page: int` | Infinite |

**How pareto does it:**
```python
@router.get("/iphones/viz/content", response_class=HTMLResponse)
def viz_content(
    price_field: Literal["launch_price_usd", "current_new_price_usd", "refurb_price_avg_usd"],
    use_tco: bool = Query(default=False),
    pareto_only: bool = Query(default=False),
    color_by_year: bool = Query(default=False),
):
```
This gives 3 x 2 x 2 x 2 = 24 combinations for each product. All 24 are pre-rendered at build time.

**Guideline:** Use `Literal`, `Enum`, `bool`, or bounded `int` for every query parameter on routes you want to freeze. If a route has an infinite parameter (like a search box), fastapi-freeze will skip it automatically and log a warning — the route stays dynamic while finite routes are frozen.

#### Database-driven types (URL generators)

When valid parameter values come from a database (e.g. product slugs), OpenAPI introspection can't discover them — the route uses `str` and gets skipped. A URL generator lists them instead. Attach it to the route with `@freeze_values`:

```python
from fastapi_freeze import freeze_values

def product_slugs():
    """Called at freeze time — DB is connected via lifespan."""
    for (slug,) in db.execute("SELECT slug FROM products").fetchall():
        yield {"slug": slug}

@app.get("/product", response_class=HTMLResponse)
@freeze_values(product_slugs)
def product(slug: str): ...
```

fastapi-freeze finds the decorator by itself, so the CLI needs no flag. Generators run inside the `TestClient` context (after lifespan), so the database is available. This is the same idea as [Frozen-Flask's URL generators](https://frozen-flask.readthedocs.io/en/latest/#url-generators) and Next.js's `generateStaticParams`. For a route you cannot decorate, pass `freeze(app, url_generators={"/product": product_slugs})`.

**Alternative: dynamic Enum.** If data is available at import time (CSV, SQLite), build a dynamic `Enum` at module level. It appears in the OpenAPI schema and fastapi-freeze enumerates it automatically. Prefer `@freeze_values` when the data needs lifespan startup.

**How pareto uses it:** Individual rows are served by `GET /iphones/viz/row?phone=<slug>` (and the same for `/macbooks`). `@freeze_values` reads the slugs from the database at freeze time. This produces 93 iPhone and 186 MacBook files, each a single `<tr>` fragment. See [examples/paretoparty.md](examples/paretoparty.md).

### 4. Stateless, side-effect-free GET routes

Every frozen route must be a **pure function of its query parameters**. Same params, same response, every time, with no side effects.

**What this means:**
- No session state, cookies, or auth tokens influencing the response
- No writes to database, cache, or filesystem during the request
- No time-dependent output (timestamps, "posted 3 minutes ago")
- No user-specific content (personalization, recommendations)
- Database reads are fine — the data just needs to be deterministic at build time

**How pareto does it:**
- Routes query a DuckDB database loaded from a static CSV file
- The build script monkey-patches the database connection to use an in-memory instance
- Every route is a pure transformation: CSV data -> computed analysis -> rendered HTML
- No auth, no sessions, no user-specific content

**Guideline:** If your route reads from a database, that's fine — fastapi-freeze uses TestClient to call your routes at build time, so the database is available during the freeze. Just ensure the data is stable (not changing between requests) and the route has no side effects.

### 5. Client-side computation for rich interactivity

Server computation is **front-loaded to build time**. Runtime interactivity is handled by **client-side JavaScript** working with the embedded data.

**How pareto does it:**
- **Build time (server):** Compute Pareto frontiers, normalize criteria, calculate performance scores, determine optimal phones
- **Runtime (client):** 3D chart rotation/zoom, raycasting for point selection, weight slider adjustments with live frontier recalculation, axis allocation UI, tooltip rendering, URL state management

The JavaScript in `scatter3d.js` (about 670 lines) handles all visualization interactivity without any server calls. When HTMX swaps in a new fragment, JavaScript reads the new embedded data and updates the chart.

**Guideline:** Move expensive computation to build time (route handlers). Keep client-side JS for presentation and interaction. The more your JS can do with embedded data alone, the richer the frozen experience.

---

## Pre-flight checklist

fastapi-freeze validates some of these automatically. Others are your responsibility.

### Automatically checked by the library

| Check | What happens if it fails |
|-------|------------------------|
| Route returns `text/html` | Non-HTML routes silently excluded |
| Route is GET | Non-GET routes silently excluded |
| All query params are finite types, or the route has `@freeze_values` | Route skipped with warning (or error in `--strict` mode) |
| No path parameters (`/items/{id}`) | Route skipped with warning (or error in `--strict` mode) |
| Total file count <= max_files (default 20,000) | `ValueError` with per-route breakdown |
| Parameter values use only letters, digits, `_`, `.` and `-` | `ValueError` naming the route and value; values become file names joined by `~` |
| Output directory is new, empty, or made by fastapi-freeze | `ValueError`; nothing is deleted |
| Each generator yields dicts with the same keys, for a path without path parameters, and is given only once | `ValueError` |
| A generator yields at least one URL | Warning; the route is skipped |
| Every param combo returns a 2xx status | `httpx.HTTPStatusError` on first failure |
| Written file count matches expected | `RuntimeError` completeness check |

### Your responsibility (not validated)

| Requirement | Why it matters |
|-------------|---------------|
| Fragments are self-contained HTML | HTMX swaps replace a target div; the fragment must work standalone |
| Data is embedded, not fetched | Frozen files can't proxy to a live API |
| Routes are stateless | TestClient calls at build time have no session/auth context |
| No side effects on GET | Build will call every param combo — writes would corrupt state |
| Static assets are `StaticFiles` mounts on the app | Every such mount is copied to its own path; a mount at `/`, or one with no directory (package-only), is skipped with a warning. `--static-dir` replaces this with one directory copied to `static/` |
| HTMX is loaded in the page | The rewriter hooks `htmx:configRequest` — no HTMX, no rewriting |

### Implicit assumptions to be aware of

| Assumption | Risk |
|------------|------|
| Every full page gets the rewriter script | If the app has no full page at all, nothing rewrites HTMX requests |
| App works with Starlette TestClient | Custom ASGI middleware or startup dependencies may need build-time workarounds (like pareto's DuckDB monkey-patch) |

---

## What won't work (anti-patterns)

| Pattern | Why it fails | Alternative |
|---------|-------------|-------------|
| `q: str` search parameter | Infinite type — can't enumerate all queries | Keep search dynamic; freeze the rest (partial freeze) |
| User authentication / sessions | Build-time TestClient has no auth context | Freeze public pages only; serve auth routes dynamically |
| Real-time data (live prices, feeds) | Data changes after freeze | Rebuild on schedule, or freeze stable data and serve live feeds dynamically |
| Server-side pagination (`page: int`) | Unbounded parameter | Use bounded pagination (`page: int = Query(ge=1, le=100)`) or client-side pagination with embedded data |
| `fetch('/api/data')` from JavaScript | Frozen site has no live API | Embed data in HTML templates instead |
| POST/PUT/DELETE routes | Only GET routes are discovered | Keep write operations on a live server |
| Path parameters (`/users/{id}`) | Route skipped with a warning (error under `--strict`); generators cannot fill them | Use query parameters (with `@freeze_values` for data), or serve these dynamically |

---

## The static SPA spectrum

Not every app is 100% freezable, and that's fine. fastapi-freeze supports **partial freezing** — finite routes become static files, infinite routes stay dynamic.

```
Fully static          Hybrid                    Fully dynamic
<--------------------------------------------------------------->

Blog / docs       Dashboard + search        Social media / SaaS
All routes frozen  Finite routes frozen      Nothing frozen
GitHub Pages       CDN + origin server       Traditional deployment
                   Static for known states
                   Dynamic for user input
```

**Pareto Party sits at "fully static"** — every interactive state is a finite combination of enums, bools and literals, plus row slugs listed by `@freeze_values`. 618 HTML files cover the entire app.

**A dashboard with search** would be hybrid — the visualization freezes (finite filter combos), but the search stays dynamic (infinite `q: str`). Deploy behind a CDN with origin fallback: frozen routes served from static files, search requests proxied to the FastAPI server.

---

## Quick reference: making an existing FastAPI+HTMX app freezable

1. **Audit your parameters.** Replace `str` params with `Literal` or `Enum` where the value set is known. Add bounds to `int` params. Where the values come from data, add `@freeze_values`.
2. **Embed data in templates.** Replace `fetch()` API calls with `<script type="application/json">` blocks populated by Jinja2.
3. **Split into fragments.** Move dynamic content into partial templates. Make the main page a static shell with HTMX swap targets.
4. **Make routes stateless.** Remove session/auth dependencies from routes you want to freeze. Use build-time database connections.
5. **Run `fastapi-freeze --strict`** to verify all routes are freezable, or omit `--strict` to see which routes get skipped.
