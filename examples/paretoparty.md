# Example: Pareto Party

[Pareto Party](https://paretoparty.com) compares used iPhones and used MacBooks on price and specifications.
It is a FastAPI and HTMX app.
fastapi-freeze writes the full site as static files.
A web server then serves these files.
No Python process runs in production.

## The routes and the static files

The site has one landing page.
Each product line (iPhones and MacBooks) has one page route and three fragment routes.

| Route | Query parameters | Static files |
|---|---|---|
| `/` | none | 1 |
| `/iphones`, `/macbooks` | none | 1 for each route |
| `/<product>/viz/content` | `price_field` (3 values), `use_tco`, `pareto_only`, `color_by_year` | 24 for each product |
| `/<product>/viz/table` | `price_field` (3 values), `use_tco`, `pareto_only`, `sort_by` (6 values), `sort_dir` (2 values) | 144 for each product |
| `/<product>/viz/row` | `phone` (one value for each row of data) | 93 for iPhones, 186 for MacBooks |

fastapi-freeze writes 618 HTML files in total.
The number of files for a route is the product of the number of values of its parameters.
Thus each new parameter multiplies the number of files.

## How the app keeps each parameter finite

fastapi-freeze must know all values of each query parameter.
The app uses three types for this:

1. A `Literal` type, for a fixed list of values:

   ```python
   PriceField = Literal["launch_price_usd", "current_new_price_usd", "refurb_price_avg_usd"]
   ```

2. A `bool` type, for an on/off control:

   ```python
   pareto_only: bool = Query(default=False)
   ```

3. An `Enum` type that the app makes from its data file at import time.
   The `/viz/row` route uses this `Enum` for its `phone` parameter.

## Why the row slugs come from the data file

The app loads its data into DuckDB in the lifespan function.
FastAPI makes the OpenAPI schema at import time, before the lifespan function runs.
fastapi-freeze reads the OpenAPI schema.
Thus the database is not available when fastapi-freeze needs the row slugs.

The app reads the same CSV file at import time, and makes one `Enum` value for each row:

```python
def _slug_enum(product: Product):
    if not product.csv_path.exists():
        return None
    df = pd.read_csv(product.csv_path)
    slugs = [_slugify(product.display_name(row)) for _, row in df.iterrows()]
    return Enum(f"{product.key.title()}Slug", {s: s for s in slugs}, type=str)
```

Later, the lifespan function loads that CSV file into DuckDB.
The `Enum` and the database use one source of data, so they agree.

If the data moves from a CSV file to a live database, use a URL generator.
Refer to [URL generators](../README.md#url-generators-database-driven-parameters).

## Procedure: build and deploy the site

1. Write the static site to the `dist/` directory:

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
