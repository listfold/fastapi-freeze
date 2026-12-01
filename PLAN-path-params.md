# Plan: path parameters as the only interface

Status: built (fastapi-freeze e768c89, Pareto 6933732).

## Problem

A generic static host (S3 website hosting, GitHub Pages, Cloudflare Pages, Netlify, a plain file server) looks up files by path only and ignores the query string.
`GET /table?sort=price` and `GET /table?sort=year` return the same object.

Today fastapi-freeze stores query-parameter fragments under `_f/` and injects an `htmx:configRequest` script that rewrites each HTMX request to that file.
That ties the frozen site to HTMX. Any other client (a plain link, `fetch`, curl, a crawler, another framework) gets the wrong file.

Goal: every frozen response is fetchable with a plain HTTP GET, from a dumb static host, by any client.

## Path parameters versus query parameters

```
https://paretoparty.com/macbooks/viz/table/price/asc/?pareto_only=true#top
                       └─────────── path ───────────┘└──── query ────┘└frag┘
```

| | Path parameter | Query parameter |
|---|---|---|
| Where | A segment of the path, `/table/{sort_by}/` | After `?`, `?sort_by=price` |
| Identified by | Position | Name |
| Optional? | No | Yes, falls back to a default |
| Order | Fixed | Any |
| Usual meaning | **Which** resource | **How** to view it: filter, sort, page |
| An HTML form makes it? | No | Yes, a GET form always makes a query string |
| A static host sees it? | Yes, it is the file lookup key | No |

Idiomatic HTTP puts view state in the query. A static host can only tell resources apart by the path.
This plan resolves the conflict in favour of the path.

## The trade-off

| We gain | We give up |
|---|---|
| Any static host works, with no config | Idiomatic `?sort=price` for view state |
| Any client works: links, `fetch`, curl, crawlers, HTMX, React | Plain HTML GET forms for the controls |
| One URL for each state, with no default or order ambiguity | Optional parameters, since every segment is required |
| The live app and the static site serve the same URLs | Short URLs, since every state is spelled out |
| Hybrid fallback is ordinary path routing | Query-parameter routes, which are no longer frozen |
| A smaller library: no rewriter, no page injection, no `_f/` | |

## Decisions

1. **Path parameters are the only interface.** fastapi-freeze freezes path-parameter routes and routes with no parameters.
2. **Query-parameter routes are skipped with a warning,** or cause an error with `strict=True`. This is the rule that already applies to infinite parameters.
3. **No service worker.** It works only in a browser where it is already installed: not for curl, crawlers or a first visit. It only imitates, inside one browser, what path parameters make true on the host.
4. **No decorator that adds path aliases to query routes.** It saves only the route-signature edit. It leaves two URLs per state on the live app, and only one of them exists on the static site, so a stale query link works in development and returns 404 in production.
5. **Bools in the path are allowed,** written `true` and `false`.
6. **Old URLs are removed.** The `_f/` tree, the rewriter script and the `_f/` links in Pareto go. There are no redirects.
7. **Bookmarking fragments is future work.** See "Future work".

## 1. URL rules

1. State lives in path segments, in the order the route declares them.
2. Every segment is required, so one state has exactly one URL.
3. Values use only `[A-Za-z0-9_.-]`, the same rule as today.
4. **Every frozen route ends with `/`.** The file is written as `<path>/index.html`. Every static host above serves that file at `<path>/`, and FastAPI serves the same URL when the route is declared with the trailing slash. fastapi-freeze warns about a route with parameters that has no trailing slash.
5. A value that reads well beats a bool: `/purchase/` versus `/tco/` reads better than `/false/` versus `/true/`. This is the app's choice.

**S3 has two endpoints.**
- **The website endpoint** (static website hosting, index document `index.html`) serves `<path>/index.html` at `<path>/`. It needs no extra config.
- **The REST endpoint** is used by CloudFront in front of a private bucket, which is the setup AWS recommends. It looks up exact object keys and has no index documents. CloudFront's "default root object" fixes `/` only.

For the REST endpoint, the README documents a CloudFront Function of a few lines that adds `index.html` to each URL that ends in `/`.
fastapi-freeze keeps one layout, `<path>/index.html`. A second `<path>.html` layout was rejected, because the live routes would then need `.html` in their paths, and the library would have two layouts to test.

## 2. Routes in the app

```python
PriceField = Literal["launch", "new", "refurb"]
SortBy     = Literal["price", "year", "storage", "battery", "weight", "value"]
SortDir    = Literal["asc", "desc"]

@router.get("/macbooks/viz/table/{price}/{tco}/{pareto_only}/{sort_by}/{sort_dir}/",
            response_class=HTMLResponse)
def viz_table(price: PriceField, tco: bool, pareto_only: bool,
              sort_by: SortBy, sort_dir: SortDir): ...
```

A value that comes from data uses `@freeze_values`, which now fills a path segment:

```python
@router.get("/macbooks/viz/row/{slug}/", response_class=HTMLResponse)
@freeze_values(lambda: [{"slug": s} for s in all_slugs()])
def viz_row(slug: str): ...
```

The live FastAPI app serves these URLs as it does now.

## 3. What a freeze writes

```
dist/
  .fastapi-freeze
  .nojekyll
  index.html                                             # /
  macbooks/index.html                                    # /macbooks/
  macbooks/viz/table/refurb/false/true/price/asc/index.html
  ...                                                    # 3·2·2·6·2 = 144
  macbooks/viz/row/macbook-air-13-m5-512gb-2026/index.html
  ...                                                    # one for each slug in the data
  static/...                                             # StaticFiles mounts, as today
```

- Each response is written to its own URL path. A full page and a fragment are written the same way, so the full-page check (`_is_full_page`) goes.
- No `_f/` directory, no script, no change to any page.
- `max_files`, the marker file and `.nojekyll` are unchanged.

## 4. Templates: the server renders the next states

Starlette's `url_path_for` builds path URLs, so no new helper is needed.

```jinja
<nav class="sort">
  {% for key in ["price", "year", "battery"] %}
    <a hx-get="{{ url_for_state(state, sort_by=key) }}"
       hx-target="#viz" {% if state.sort_by == key %}aria-current="true"{% endif %}>{{ key }}</a>
  {% endfor %}
</nav>
```

`url_for_state` is the app's own few-line Jinja global around `url_path_for`.

- Toggles and sort controls become links, one for each next state.
- A `<select>` becomes a row of links, or uses the full URL as each option value with one line of the app's own JavaScript: `htmx.ajax('GET', this.value, '#viz')`.
- Every `hx-get` also works as a plain `href`.

## 5. Changes to fastapi-freeze

1. `_introspect.py`:
   - Accept path parameters with finite types and enumerate them, as query parameters are enumerated today.
   - Skip routes with query parameters, with a warning, or raise with `strict=True`.
   - `@freeze_values` items supply path values. Their keys must equal the route's path parameters.
2. `_core.py`:
   - Write each response to `route.path.format(**values)` + `index.html`.
   - Delete `_inject`, `_is_full_page`, the `pages` and `plain_pages` handling, and the default-page fetch.
   - Warn about a route with parameters and no trailing slash.
3. Delete `_rewriter.py` and `SEP`.
4. Tests: replace the rewriter and `_f/` tests with path-layout tests. Add tests for query-route skipping, the trailing-slash warning and `@freeze_values` on a path route.
5. Docs: rewrite the README, GUIDE and `examples/paretoparty.md` for path parameters. Put the trade-off table in the README. Remove the "CDN + origin fallback" section's `_f/` paths. Add the CloudFront Function for S3 REST-endpoint setups.

## 6. Changes to Pareto

1. Change `/viz/content`, `/viz/table` and `/viz/row` to path routes with trailing slashes, for both products.
2. Turn the controls into server-rendered links. How much of the current control code is form-driven is not yet measured.
3. Rebuild `dist/` and deploy. `rsync --delete` removes the old `_f/` tree from the server.

## Future work

1. **Bookmarking fragments.** A static host cannot serve a fragment to HTMX and a full page to a browser at the same URL. There are two candidate designs:
   - Every state URL is a full page, and HTMX takes the part it needs with `hx-select`. This keeps one file per state, but each swap downloads the whole page.
   - Separate page and fragment files, where `hx-push-url` puts the page URL in the address bar. This keeps swaps small, but doubles the file count.
2. **Query strings,** if an app ever needs them: an optional service worker that reads a manifest of the routes. The design above leaves room for it.
