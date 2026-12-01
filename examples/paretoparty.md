# Example: Pareto Party

[Pareto Party](https://paretoparty.com) compares used iPhones and used MacBooks on price and specifications.
It is a FastAPI and HTMX app.
fastapi-freeze writes the full site as static files.
A web server then serves these files.
No Python process runs in production.

## The routes and the static files

The site has one landing page.
Each product line (iPhones and MacBooks) has one page route and three fragment routes.
Each route keeps its state in path parameters, and each route ends with `/`.

| Route | Path parameters | Static files |
|---|---|---|
| `/` | none | 1 |
| `/iphones/`, `/macbooks/` | none | 1 for each route |
| `/<product>/viz/content/{price_field}/{use_tco}/` | `price_field` (3 values), `use_tco` (2 values) | 6 for each product |
| `/<product>/viz/table/{sort_by}/{sort_dir}/` | `sort_by` (5 values), `sort_dir` (2 values) | 10 for each product |
| `/<product>/viz/row/{slug}/` | `slug` (values from data) | 93 for iPhones, 186 for MacBooks |

fastapi-freeze writes 314 HTML files in about 11 seconds. With the static assets, `dist/` is about 5 MB.
This is far below the default limit of 20,000 files.
The number of files for a route is the product of the number of values of its parameters.
Thus each new parameter multiplies the number of files.

Each URL is written to `<url path>/index.html`. For example, the file for `GET /iphones/viz/content/launch_price_usd/true/` is `iphones/viz/content/launch_price_usd/true/index.html`.
The live app and the static site answer the same URL.
Thus any HTTP client can get a fragment: a browser, HTMX, `fetch` or curl.

If the number of files becomes too large, do these steps in this order:

1. Keep each parameter whose values come from data on a route of its own. The `/viz/row/{slug}/` route does this.
2. Keep each parameter only on the routes that use it. The table does not use the price controls, so its route does not have them.
3. Do sort operations in the browser. Sort options alone multiply the files of each `/viz/table/` route by 10.
4. Freeze only the important part of the data, and let a FastAPI server answer the other requests. Refer to "CDN + origin fallback" in the [README](../README.md).

## How the app keeps each parameter finite

fastapi-freeze must know all values of each path parameter.
The app uses three methods for this:

1. A `Literal` type, for a fixed list of values:

   ```python
   PriceField = Literal["launch_price_usd", "current_new_price_usd", "refurb_price_avg_usd"]
   ```

2. A `bool` type, for an on/off control. fastapi-freeze writes the values `true` and `false`:

   ```python
   use_tco: bool
   ```

3. A URL generator, for a parameter whose values come from data.
   The `/viz/row/{slug}/` route uses a URL generator for its `slug` parameter.

## How the controls make the URLs

A static host ignores the query string.
Thus a control must request the full path URL. It must not send a form or a query string.

- **Sort links in the table.** The server renders each link with the URL of the next state, for example `/iphones/viz/table/model_year/desc/`. HTMX requests that URL.
- **Price controls.** These controls are outside the fragment that HTMX replaces. Thus the server cannot render the next state into them. The Alpine store keeps the price and the TCO value. When one of them changes, the store makes the URL and calls `htmx.ajax`:

  ```javascript
  htmx.ajax("GET", `${BASE_PATH}/viz/content/${this.priceField}/${this.useTco}/`, "#content");
  ```

## Parameters whose values come from data

The `/viz/row/{slug}/` route has one parameter, `slug`, for example `iphone-15-pro-256gb`.
A slug is a string, so its type does not limit its values.
Only the data knows which slugs exist.

fastapi-freeze gets the values of a parameter from its type.
For a `str` parameter, it cannot know the values, so it skips the route.
To get the values, it must read the data. This causes a problem of order:

1. fastapi-freeze reads the types before the app starts.
2. The app loads its data into the database when it starts, in the lifespan function.

fastapi-freeze has two solutions for this problem.

**Solution 1: a URL generator.**
A URL generator is a function that lists the URLs to freeze for a route.
You attach it to the route with the `@freeze_values` decorator.
fastapi-freeze calls it after the lifespan function, so it can read the database.
It supplies the parameter values that the type cannot supply.
The CLI finds the decorator, so it needs no extra option.
Refer to [URL generators](../README.md#url-generators-database-driven-parameters).

**Solution 2: an `Enum` from a file, at import time.**
If the data is also in a file, the app can read that file at import time.
It then makes an `Enum` of the values, and uses that `Enum` as the type of the parameter.
Use this solution only if you cannot use a URL generator.

Pareto Party uses solution 1.
Its data is a CSV file, but the generator reads the database that the lifespan function loads.
Thus the app reads the data from one place only:

```python
def row_slugs():
    return [{"slug": _slugify(product.display_name(r))} for _, r in load(get_db()).iterrows()]

@router.get(f"{base}/viz/row/{{slug}}/", response_class=HTMLResponse)
@freeze_values(row_slugs)
def viz_row(request: Request, slug: str, db: Database = Depends(get_db)):
    ...
```

A page view can leave out some data, for example items that have no price.
If a slug identifies an item that the view leaves out, the `/viz/row/{slug}/` route returns an empty fragment.

## Procedure: build and deploy the site

1. Write the static site to the `dist/` directory.
   If `dist/` is not empty and fastapi-freeze did not make it, the build stops and deletes nothing.

   ```bash
   uv run fastapi-freeze pareto.main:app -o dist
   ```

2. Serve the static site on your computer:

   ```bash
   uv run python -m http.server 8080 -d dist --bind 127.0.0.1
   ```

3. Open `http://127.0.0.1:8080` in a browser, and examine the site.

4. **Caution: make sure that `dist/` contains the full site before you do this step. The `--delete` option removes each file on the server that is not in `dist/`.**
   Copy the `dist/` directory to the server:

   ```bash
   rsync -avz --delete dist/ <user>@<host>:/var/www/paretoparty/
   ```

On the server, Caddy serves `/var/www/paretoparty` as a static site.
