# Example: Pareto Party

[Pareto Party](https://paretoparty.com) compares used iPhones and used MacBooks on price and specifications.
It is a FastAPI and HTMX app.
fastapi-freeze writes the full site as static files.
A web server then serves these files.
No Python process runs in production.

## The routes and the static files

The site has one landing page.
Each product line (iPhones and MacBooks) has one page route and two fragment routes.
Each route keeps its state in path parameters, and each route ends with `/`.

| Route | Path parameters | Static files |
|---|---|---|
| `/` | none | 1 |
| `/iphones/`, `/macbooks/` | none | 1 for each route |
| `/<product>/viz/content/{price_field}/{use_tco}/` | `price_field` (3 values), `use_tco` (2 values) | 6 for each product |
| `/<product>/viz/table/{sort_by}/{sort_dir}/` | `sort_by` (5 values), `sort_dir` (2 values) | 10 for each product |

fastapi-freeze writes 35 HTML files in about 2 seconds. With the static assets, `dist/` is about 4 MB.
This is far below the default limit of 20,000 files.
The number of files for a route is the product of the number of values of its parameters.
Thus each new parameter multiplies the number of files.

Each URL is written to `<url path>/index.html`. For example, the file for `GET /iphones/viz/content/launch_price_usd/true/` is `iphones/viz/content/launch_price_usd/true/index.html`.
The live app and the static site answer the same URL.
Thus any HTTP client can get a fragment: a browser, HTMX, `fetch` or curl.

If the number of files becomes too large, do these steps in this order:

1. Keep each parameter whose values come from data on a route of its own.
2. Keep each parameter only on the routes that use it. The table does not use the price controls, so its route does not have them.
3. Do sort operations in the browser. Sort options alone multiply the files of each `/viz/table/` route by 10.
4. Freeze only the important part of the data, and let a FastAPI server answer the other requests. Refer to "CDN + origin fallback" in the [README](../README.md).

## How the app keeps each parameter finite

fastapi-freeze must know all values of each path parameter.
The app uses two methods for this:

1. A `Literal` type, for a fixed list of values:

   ```python
   PriceField = Literal["launch_price_usd", "current_new_price_usd", "refurb_price_avg_usd"]
   ```

2. A `bool` type, for an on/off control. fastapi-freeze writes the values `true` and `false`:

   ```python
   use_tco: bool
   ```

## How the controls make the URLs

A static host ignores the query string.
Thus a control must request the full path URL. It must not send a form or a query string.

- **Sort links in the table.** The server renders each link with the URL of the next state, for example `/iphones/viz/table/model_year/desc/`. HTMX requests that URL.
- **Price controls.** These controls are outside the fragment that HTMX replaces. Thus the server cannot render the next state into them. The Alpine store keeps the price and the TCO value. When one of them changes, the store makes the URL and calls `htmx.ajax`:

  ```javascript
  htmx.ajax("GET", `${BASE_PATH}/viz/content/${this.priceField}/${this.useTco}/`, "#content");
  ```

## Parameters whose values come from data

Pareto Party has no parameter whose values come from data.
If your app has one, for example a slug from a database, use a URL generator.
Refer to [URL generators](../README.md#url-generators-database-driven-parameters).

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
