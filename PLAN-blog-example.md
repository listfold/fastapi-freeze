# Plan: blog example on GitHub Pages, with base-path support

Status: built (444cd06 library, bbd49c3 blog and workflow, 846297c docs). Pages must still be enabled by hand.

## Goal

1. Replace `examples/` with a complete FastAPI app: a small blog, built with uv.
2. Freeze it and host it on the repo's GitHub Pages site, `https://listfold.github.io/fastapi-freeze/`.
3. Keep the example out of the published package (wheel and sdist).
4. Make the README use the blog as its example, not Pareto. Delete `examples/paretoparty.md`.

Goal 2 needs a library change, because a project Pages site is served under a subpath.

## Part 1: base path (library change)

### The problem

GitHub Pages serves a project site at `https://<user>.github.io/<repo>/`.
The frozen file `dist/posts/hello/index.html` is served at `/fastapi-freeze/posts/hello/`.
So every link in a page must start with `/fastapi-freeze`, while the files keep their route paths.

The base path depends on the deployment, not on the app:

| Deployment | Base path |
|---|---|
| User or org Pages site (`<user>.github.io` repo), or a custom domain | none |
| Project Pages site (`<user>.github.io/<repo>/`) | `/<repo>` |
| Any static host, site under a subfolder | `/<subfolder>` |
| Live app behind a proxy at a subpath | `uvicorn --root-path /<subfolder>`; the app is unchanged |
| Hybrid: frozen pages and a live app on one origin | `--base-path` must equal the proxy's `--root-path` |
| Local preview (`python -m http.server -d dist`) | none |

So the base path is a build option, not a value written into the app.

### Prior art

The approach matches the static-site generators. Hugo has `baseURL`, Astro `base` and Next.js `basePath`. All of them set the prefix at build time, and the app builds its links with a URL helper.
Frozen-Flask is the closest match. It sets the WSGI `SCRIPT_NAME` (the equivalent of ASGI `root_path`) on its test client, so `url_for` adds the prefix. (This is from memory; its docs page did not load.)

**Rejected: relative links** (the MkDocs default, Frozen-Flask's `FREEZER_RELATIVE_URLS`). One build would deploy anywhere. But links inside an HTMX fragment resolve against the page's URL, not the fragment's, so they break after a swap.

### What was checked (FastAPI 0.135.1, Starlette 0.52.1)

- `TestClient(app, root_path="/ff")` sets `scope["root_path"]`. `request.url_for(...).path` then gives `/ff/...`, for routes and for `StaticFiles`.
- `request.url_for(...)` without `.path` gives `http://testserver/...`, which is wrong in a frozen page.
- If the app sets `FastAPI(root_path=...)`, that value wins over the client's.
- With a root path, uvicorn and the ASGI spec put the prefix in `scope["path"]` too.
  - **Request `/ff/posts/a/`, not `/posts/a/`.** Without the prefix, three things differ from a live deployment:
    - `StaticFiles` returns 404;
    - the trailing-slash redirect drops the prefix;
    - `request.url.path` differs from `url_for(...).path` (active nav links, canonical tags).
  - With the prefix, all three behave like uvicorn.

### Design

1. `freeze(app, ..., base_path: str = "")` and the CLI option `--base-path`.
   - Normalise it to `"/" + base_path.strip("/")`. An empty result means none.
   - Empty means "use `app.root_path`, if the app sets one". Raise `ValueError` only when both are set and differ.
2. Fetch `base_path + url` with `TestClient(app, root_path=base_path)`. Write the file at the unprefixed route path, as today.
3. The link check:
   - Resolve each link against `base_path + page_url`, so relative links such as `../b/` resolve correctly.
   - With a base path, a local link must start with `<base_path>/`. The check strips the prefix, then looks up the file.
   - A link without the prefix is broken. This catches hard-coded `"/posts/..."` strings in templates.
   - A link to `http://testserver/...` is broken. It means a template used `url_for(...)` without `.path`.
4. A README section, "Deploy under a subpath (GitHub Pages project sites)":
   - build links with `{{ url_for('post', slug=s).path }}`; `Jinja2Templates` already exposes `url_for`, so no helper is needed;
   - the `--base-path` option, and the deployment table above;
   - why the links are not relative (HTMX);
   - local preview: `fastapi-freeze app:app -o preview/fastapi-freeze --base-path /fastapi-freeze`, then `python -m http.server -d preview`. Or build without `--base-path`;
   - the hybrid rule: `--base-path` equals the proxy's `--root-path`. A different origin needs absolute URLs and is out of scope.
5. Tests:
   - links are prefixed and files are not;
   - static assets resolve under the prefix;
   - a relative link passes the check;
   - a link without the prefix is reported;
   - a `testserver` link is reported;
   - `app.root_path` alone works, and a conflict raises;
   - normalisation (`"ff"`, `"/ff/"`, `"/"`, `""`).

## Part 2: the blog example

### Layout

```
examples/blog/
  pyproject.toml   # its own uv project; package = false
  uv.lock          # committed; CI runs with --locked
  README.md        # how to run, freeze, preview
  main.py
  posts/*.md       # 3-4 short posts, each with a small "key: value" header above a --- line
  templates/       # base.html, index.html, post.html, _list.html
  static/style.css
.github/workflows/pages.yml
```

- Dependencies: `fastapi`, `jinja2`, `markdown`, and `fastapi-freeze` from `[tool.uv.sources] fastapi-freeze = { path = "../..", editable = true }`. Dev: `uvicorn`.
- No separate test suite: the `--strict` freeze in CI is the test. It fails on a skipped route, a broken link, or a non-2xx response.

### Routes

| Route | Feature | Files |
|---|---|---|
| `/` | page with no parameters | 1 |
| `/posts/{slug}/` | `@freeze_values`: slugs from the posts loaded in the lifespan | one for each post |
| `/list/{order}/` | `Literal["newest", "oldest"]`; HTMX swaps the post list on `/` | 2 |

- The posts are read in the lifespan into `app.state`. This shows that a generator runs after startup.
- Every link uses `url_for(...).path`.
- HTMX is loaded from a CDN.

### Workflow `.github/workflows/pages.yml`

- **Triggers:**
  - a pull request runs the build only;
  - a push to `main` builds and deploys;
  - a manual run.
  - Paths: `examples/blog/**`, `src/**`, the workflow file.
- **Build job:**
  1. `actions/checkout`;
  2. `astral-sh/setup-uv`;
  3. `actions/configure-pages`, with an `id`;
  4. `uv run --locked --directory examples/blog fastapi-freeze main:app -o dist --strict --base-path "${{ steps.pages.outputs.base_path }}"`;
  5. `actions/upload-pages-artifact` (v5) with `path: examples/blog/dist`.
  - The `base_path` output is `/<repo>` for a project site and empty for a user site or a custom domain, so the workflow is right for every Pages setup.
- **Deploy job** (push and manual only):
  - `needs: build`;
  - `environment: github-pages`;
  - `actions/deploy-pages`.
- **Permissions:** `contents: read`, `pages: write`, `id-token: write`.
- **Concurrency:** group `pages`.
- Action major versions: use the current ones from GitHub's Pages starter workflow. Check them when writing the file.

**You must do one step by hand:** in the repo, go to Settings → Pages → Source and choose "GitHub Actions". I will not change repo settings.

## Part 3: keep the example out of the package

- The wheel already ships only `src/fastapi_freeze`.
- The sdist includes every file that is not git-ignored. A trial `uv build` confirmed that it would include `examples/`.
- Add `[tool.hatch.build.targets.sdist] exclude = ["examples", ".github", "PLAN-*.md", "**/.idea"]`. The untracked `src/fastapi_freeze/.idea/` would also end up in the sdist.
- Check with `uv build`, and list both artifacts.

## Part 4: docs

1. README:
   - the intro links to the blog's Pages URL, not paretoparty.com;
   - the Examples section points to `examples/blog/`;
   - the URL-generator section uses the blog's post-slug code;
   - the subpath section from Part 1.
   - The "Guide" line can still say the GUIDE is based on Pareto Party.
2. Delete `examples/paretoparty.md`. Point GUIDE.md's two links to it at `https://paretoparty.com`.
3. Fix `[project.urls] Repository`: `github.com/iainland/...` becomes `github.com/listfold/fastapi-freeze`.

## Commits

1. **Library:** `base_path` and `--base-path`, the link-check change, tests, and the README subpath section.
2. **Example:** `examples/blog/`, the workflow, and the sdist exclude.
3. **Docs:** README to use the blog, delete `paretoparty.md`, fix the GUIDE links and the Repository URL.

## Open question

**Post content:** I would write 3-4 short posts that explain fastapi-freeze itself (how freezing works, path parameters, base paths). Or would you rather supply posts?
